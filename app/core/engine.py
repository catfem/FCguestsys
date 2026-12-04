"""Face detection + embedding engines.

The default engine uses two open-source models from the OpenCV Model Zoo:

* **YuNet** — a fast, accurate CNN face detector that also returns 5 facial landmarks.
* **SFace** — a face recognition network producing 128-d embeddings, compared by cosine similarity.

Any object implementing :class:`FaceEngine` can be plugged in instead (e.g. InsightFace).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np


class ModelsNotFoundError(FileNotFoundError):
    """Raised when the ONNX model files are missing."""


@dataclass(frozen=True, slots=True)
class DetectedFace:
    box: tuple[int, int, int, int]  # x, y, width, height in image pixels
    score: float  # detector confidence (0..1)
    embedding: np.ndarray  # L2-normalised float32 vector
    thumbnail: np.ndarray  # aligned face crop (BGR)
    # Turned toward the camera and in focus: a fair test of who it is. Someone walking past
    # is often caught turned away or blurred; not knowing such a face says little.
    clear: bool = True

    @property
    def area(self) -> int:
        return self.box[2] * self.box[3]


@dataclass(frozen=True, slots=True)
class FaceLocation:
    box: tuple[int, int, int, int]  # x, y, width, height in image pixels
    score: float


class FaceEngine(Protocol):
    """Detects faces in a BGR image and returns them with normalised embeddings.

    An engine may also offer ``locate(image) -> list[FaceLocation]``: detection without
    embeddings, used to keep the kiosk's face box on a moving face. Without it, FaceService
    falls back to ``analyze``.
    """

    name: str

    def analyze(self, image: np.ndarray) -> list[DetectedFace]: ...


def l2_normalize(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, dtype=np.float32).ravel()
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else vector


# A face counts as clear when the nose sits near the middle between the eyes (not turned more
# than about 40 degrees), between the eyes and the mouth (not tipped far up or down), and the
# face is sharp enough: fast walking smears it sideways until no one can be told apart.
MAX_TURN = 0.45  # nose off the eyes' midpoint, sideways, in eye distances
NOSE_HEIGHT = (0.2, 0.85)  # nose from the eyes toward the mouth (0 at the eyes, 1 at the mouth)
# Detail over contrast in the middle of the face, in the blurrier direction (walking smears
# sideways and leaves the up-down detail). Below this, SFace mostly stops telling people apart.
MIN_SHARPNESS = 0.03


def face_is_clear(landmarks: np.ndarray, aligned: np.ndarray) -> bool:
    """Whether a face is frontal and sharp enough to judge, from YuNet's five landmarks
    (eye, eye, nose, mouth corner, mouth corner as x, y pairs) and SFace's 112 px aligned crop."""
    points = np.asarray(landmarks, dtype=np.float64).reshape(5, 2)
    eye_a, eye_b, nose, mouth_a, mouth_b = points
    across = eye_b - eye_a
    eye_distance = float(np.linalg.norm(across))
    if eye_distance < 1:
        return False
    across /= eye_distance
    down = np.array([-across[1], across[0]])  # perpendicular to the eyes, so a tilted head is fine
    eyes = (eye_a + eye_b) / 2
    mouth_drop = float(np.dot((mouth_a + mouth_b) / 2 - eyes, down))
    if abs(mouth_drop) < 1:
        return False
    turn = abs(float(np.dot(nose - eyes, across))) / eye_distance
    height = float(np.dot(nose - eyes, down)) / mouth_drop
    if turn > MAX_TURN or not NOSE_HEIGHT[0] <= height <= NOSE_HEIGHT[1]:
        return False
    gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY).astype(np.float64)
    middle = gray[16:96, 16:96]
    contrast = float(middle.var())
    if contrast < 1:
        return False
    across_detail = float(cv2.Sobel(middle, cv2.CV_64F, 2, 0, ksize=3).var())
    up_down_detail = float(cv2.Sobel(middle, cv2.CV_64F, 0, 2, ksize=3).var())
    return min(across_detail, up_down_detail) / contrast >= MIN_SHARPNESS


def _quiet_opencv_logs() -> None:
    """OpenCV 5 logs a harmless backend warning per model load; keep the console clean."""
    logging_utils = getattr(getattr(cv2, "utils", None), "logging", None)
    if logging_utils is not None:
        logging_utils.setLogLevel(logging_utils.LOG_LEVEL_ERROR)


class OpenCVFaceEngine:
    """YuNet detector + SFace recogniser, running on OpenCV's DNN module (CPU)."""

    name = "OpenCV YuNet + SFace"
    BOX_SCORE_THRESHOLD = 0.7

    def __init__(
        self,
        detector_path: Path,
        recognizer_path: Path,
        score_threshold: float = 0.85,
        nms_threshold: float = 0.3,
    ) -> None:
        missing = [str(p) for p in (detector_path, recognizer_path) if not Path(p).is_file()]
        if missing:
            raise ModelsNotFoundError(
                "Face models not found: "
                + ", ".join(missing)
                + ". Run `python scripts/download_models.py` first."
            )
        _quiet_opencv_logs()
        self._detector = cv2.FaceDetectorYN.create(
            str(detector_path), "", (320, 320), score_threshold, nms_threshold, 5000
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(recognizer_path), "")
        # OpenCV DNN nets are not thread-safe; FastAPI runs sync endpoints in a thread pool.
        self._lock = threading.Lock()
        # A second detector for the live face box, with its own lock so a recognition scan never
        # holds it up. Its frames are small (320 px), where faces score lower, and a box needs
        # less certainty than an identification, hence the lower threshold.
        self._box_detector = cv2.FaceDetectorYN.create(
            str(detector_path),
            "",
            (320, 320),
            min(score_threshold, self.BOX_SCORE_THRESHOLD),
            nms_threshold,
            5000,
        )
        self._box_lock = threading.Lock()

    def locate(self, image: np.ndarray) -> list[FaceLocation]:
        """Face boxes only (YuNet, no SFace): a few milliseconds on a 320 px frame."""
        height, width = image.shape[:2]
        with self._box_lock:
            self._box_detector.setInputSize((width, height))
            _, detections = self._box_detector.detect(image)
        if detections is None:
            return []
        locations = []
        for row in detections:
            x, y, w, h = (round(float(v)) for v in row[:4])
            locations.append(FaceLocation(box=(max(x, 0), max(y, 0), w, h), score=float(row[14])))
        return locations

    def analyze(self, image: np.ndarray) -> list[DetectedFace]:
        height, width = image.shape[:2]
        with self._lock:
            self._detector.setInputSize((width, height))
            _, detections = self._detector.detect(image)
            if detections is None:
                return []

            faces: list[DetectedFace] = []
            for row in detections:
                aligned = self._recognizer.alignCrop(image, row)
                embedding = self._recognizer.feature(aligned)
                x, y, w, h = (round(float(v)) for v in row[:4])
                faces.append(
                    DetectedFace(
                        box=(max(x, 0), max(y, 0), w, h),
                        score=float(row[14]),
                        embedding=l2_normalize(embedding),
                        thumbnail=aligned,
                        clear=face_is_clear(row[4:14], aligned),
                    )
                )
        return faces
