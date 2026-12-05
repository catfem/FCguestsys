"""Face detection + embedding engines.

The default engine uses open-source models:

* **YuNet** (OpenCV Model Zoo) — a fast, accurate CNN face detector that also returns 5 facial
  landmarks.
* **SFace** (OpenCV Model Zoo) — a face recognition network producing 128-d embeddings.
* Optionally more recognition models (see recognizers.py), whose embeddings are appended to
  SFace's and whose scores are weighed together with it.

Any object implementing :class:`FaceEngine` can be plugged in instead.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.core.recognizers import SFACE, ModelSpec


class ModelsNotFoundError(FileNotFoundError):
    """Raised when the ONNX model files are missing."""


@dataclass(frozen=True, slots=True)
class DetectedFace:
    box: tuple[int, int, int, int]  # x, y, width, height in image pixels
    score: float  # detector confidence (0..1)
    # float32: one L2-normalised block per recognition model (just SFace's, by default).
    embedding: np.ndarray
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

    Faces narrower than ``min_width`` pixels may be left out (saving the work of embedding
    them). An engine may also offer ``locate(image) -> list[FaceLocation]``: detection without
    embeddings, used to keep the kiosk's face box on a moving face (without it, FaceService falls
    back to ``analyze``); and ``models`` (the ModelSpec of each block of its embeddings, in
    order) with ``extra_embedding(aligned)`` (the blocks after the first, from an aligned face
    such as a saved thumbnail). Without ``models`` an embedding is one plain vector.
    """

    name: str

    def analyze(self, image: np.ndarray, min_width: int = 0) -> list[DetectedFace]: ...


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

# Frame widths at which faces are looked for again, beside the frame's own size. YuNet finds a
# small face at one size and misses it at another, and the noise of a dim room that hides a
# face in a large frame averages out in a smaller one. The kiosk's live face box (640 px
# frames: 640 and 400) and its scans (960 px frames: 960, 640 and 400) look at the same sizes,
# so every face the kiosk draws a box on is also found by the scan that names it.
ALSO_AT_WIDTHS = (640, 400)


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
    """YuNet detector + SFace recogniser (+ `extra_models`), on OpenCV's DNN module (CPU)."""

    detector = "OpenCV YuNet"
    BOX_SCORE_THRESHOLD = 0.7

    def __init__(
        self,
        detector_path: Path,
        recognizer_path: Path,
        score_threshold: float = 0.85,
        nms_threshold: float = 0.3,
        extra_models: Sequence[tuple[ModelSpec, Path]] = (),
    ) -> None:
        paths = [detector_path, recognizer_path, *(path for _, path in extra_models)]
        missing = [str(p) for p in paths if not Path(p).is_file()]
        if missing:
            raise ModelsNotFoundError(
                "Face models not found: "
                + ", ".join(missing)
                + ". Run `python scripts/download_models.py` first."
            )
        _quiet_opencv_logs()
        self._score_threshold = score_threshold
        # A box needs less certainty than an identification, and faces score lower in small
        # frames: the live face box, and scans at the smaller sizes, use this lower threshold.
        self._box_threshold = min(score_threshold, self.BOX_SCORE_THRESHOLD)
        self._detector = cv2.FaceDetectorYN.create(
            str(detector_path), "", (320, 320), score_threshold, nms_threshold, 5000
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(recognizer_path), "")
        self._extra = [(spec, cv2.dnn.readNetFromONNX(str(path))) for spec, path in extra_models]
        self.models: tuple[ModelSpec, ...] = (SFACE, *(spec for spec, _ in self._extra))
        self.name = "OpenCV YuNet + " + " + ".join(model.title for model in self.models)
        # OpenCV DNN nets are not thread-safe; FastAPI runs sync endpoints in a thread pool.
        self._lock = threading.Lock()
        # A second detector for the live face box, with its own lock so a recognition scan never
        # holds it up.
        self._box_detector = cv2.FaceDetectorYN.create(
            str(detector_path), "", (320, 320), self._box_threshold, nms_threshold, 5000
        )
        self._box_lock = threading.Lock()

    def locate(self, image: np.ndarray) -> list[FaceLocation]:
        """Face boxes only (YuNet, no SFace): a few milliseconds on a 640 px frame."""
        with self._box_lock:
            found = _detect_at_sizes(
                self._box_detector, image, self._box_threshold, self._box_threshold
            )
        return [FaceLocation(box=_box(full), score=float(full[14])) for full, _, _ in found]

    def analyze(self, image: np.ndarray, min_width: int = 0) -> list[DetectedFace]:
        with self._lock:
            found = _detect_at_sizes(
                self._detector, image, self._score_threshold, self._box_threshold
            )
            faces: list[DetectedFace] = []
            for full, row, source in found:
                if full[2] < min_width:
                    continue
                # Aligned in the copy the face was found in: where noise hid it in the full
                # frame, the smaller copy also gives the recognisers the cleaner face.
                aligned = self._recognizer.alignCrop(source, row)
                embedding = l2_normalize(self._recognizer.feature(aligned))
                if self._extra:
                    embedding = np.concatenate([embedding, self._extra_embedding(aligned)])
                faces.append(
                    DetectedFace(
                        box=_box(full),
                        score=float(full[14]),
                        embedding=embedding,
                        thumbnail=aligned,
                        clear=face_is_clear(row[4:14], aligned),
                    )
                )
        return faces

    def extra_embedding(self, aligned: np.ndarray) -> np.ndarray:
        """The extra models' blocks for an aligned face (112 x 112, as `analyze` aligns them)."""
        with self._lock:
            return self._extra_embedding(aligned)

    def _extra_embedding(self, aligned: np.ndarray) -> np.ndarray:
        blocks = []
        for spec, net in self._extra:
            mean = (spec.mean, spec.mean, spec.mean)
            net.setInput(cv2.dnn.blobFromImage(aligned, spec.scale, (112, 112), mean, swapRB=True))
            blocks.append(l2_normalize(net.forward()))
        return np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.float32)


def _box(row: np.ndarray) -> tuple[int, int, int, int]:
    x, y, w, h = (round(float(v)) for v in row[:4])
    return max(x, 0), max(y, 0), w, h


def _detect_at_sizes(
    detector, image: np.ndarray, threshold: float, smaller_threshold: float
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """YuNet on the image (with `threshold`), then on copies ALSO_AT_WIDTHS wide where those
    are smaller (with `smaller_threshold`).

    One entry per face, from the largest size it was found at: (row in the image's pixels, row
    in the pixels of the copy it was found in, that copy). Rows are YuNet's: box, five
    landmarks, score.
    """
    height, width = image.shape[:2]
    sizes = [(image, threshold)]
    for also in ALSO_AT_WIDTHS:
        if also < width * 0.9:
            size = (also, max(1, round(height * also / width)))
            sizes.append((cv2.resize(image, size, interpolation=cv2.INTER_AREA), smaller_threshold))
    found: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    try:
        for source, score in sizes:
            source_height, source_width = source.shape[:2]
            detector.setInputSize((source_width, source_height))
            detector.setScoreThreshold(score)
            _, detections = detector.detect(source)
            for row in [] if detections is None else detections:
                full = row.copy()
                full[0:14:2] *= width / source_width
                full[1:14:2] *= height / source_height
                if not any(_same_face(full, kept) for kept, _, _ in found):
                    found.append((full, row, source))
    finally:
        detector.setScoreThreshold(threshold)
    return found


def _same_face(a: np.ndarray, b: np.ndarray) -> bool:
    """Two detections of one face: centres closer than half the wider box."""
    ax, ay = a[0] + a[2] / 2, a[1] + a[3] / 2
    bx, by = b[0] + b[2] / 2, b[1] + b[3] / 2
    return bool(np.hypot(ax - bx, ay - by) < max(a[2], b[2]) / 2)
