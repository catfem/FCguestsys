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
                    )
                )
        return faces
