"""A real face, or a photo or a screen held up to the camera? (FC_LIVENESS_MODELS)

Two small anti-spoofing networks from Minivision's Silent-Face-Anti-Spoofing (Apache-2.0),
turned into ONNX files by scripts/minifasnet.py when the models are downloaded. Each looks at
the face together with some of what is around it (MiniFASNetV2 a square 2.7 face boxes wide,
MiniFASNetV1SE 4 boxes wide: enough to take in the edge of a phone or of a sheet of paper),
shrunk to 80 x 80 pixels, and says how likely it is to be a real face. The kiosk weighs the
two, MiniFASNetV1SE more, and does not sign anyone in whose face scores below
FC_LIVENESS_THRESHOLD; services/access.py averages a person's last few scans first.

Measured on simulated kiosk frames (34 faces, in six kinds of light and blur, three frames
each): at the default 25% + 75% and 0.5, 6% of real faces were taken for photos, mostly in very
dark or blurred frames; 85% of faces shown on a phone screen and 65% of faces on paper were
stopped. Real attacks and real rooms differ: try it at the kiosk with a phone (README).
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.core.recognizers import parse_weights


@dataclass(frozen=True, slots=True)
class LivenessSpec:
    name: str  # in FC_LIVENESS_MODELS
    title: str  # shown on the System page
    file: str  # in FC_MODELS_DIR
    scale: float  # how much around the face it looks at, in face boxes
    size: int = 80  # input pixels (square)


MINIFASNET_V2 = LivenessSpec("minifasnetv2", "MiniFASNetV2", "minifasnet_v2.onnx", 2.7)
MINIFASNET_V1SE = LivenessSpec("minifasnetv1se", "MiniFASNetV1SE", "minifasnet_v1se.onnx", 4.0)
LIVENESS_MODELS: dict[str, LivenessSpec] = {m.name: m for m in (MINIFASNET_V2, MINIFASNET_V1SE)}
DEFAULT_LIVENESS = "minifasnetv2:0.25,minifasnetv1se:0.75"
DEFAULT_LIVENESS_THRESHOLD = 0.5
REAL = 1  # the networks' class for a real face (0 and 2 are two kinds of spoof)
OFF = {"", "off", "none", "no", "false", "0"}


def parse_liveness(text: str) -> dict[str, float]:
    """``"minifasnetv2:0.25,minifasnetv1se:0.75"`` -> weights; ``"off"`` -> ``{}``.

    Raises ValueError for an unknown model or a bad weight.
    """
    if text.strip().lower() in OFF:
        return {}
    return parse_weights(text, LIVENESS_MODELS, "anti-spoofing model")


def training_box(box: Sequence[float]) -> tuple[float, float, float, float]:
    """YuNet's face box as the detector the networks were trained with drew it: 14% wider,
    14% shorter and a little lower (measured on the same faces)."""
    x, y, w, h = (float(v) for v in box)
    width, height = 1.14 * w, 0.86 * h
    centre_x, centre_y = x + w / 2, y + h / 2 + 0.09 * w
    return centre_x - width / 2, centre_y - height / 2, width, height


def surroundings(
    image_width: int, image_height: int, box: Sequence[float], scale: float
) -> tuple[int, int, int, int]:
    """The part of the image a network looks at: `box` grown `scale` times about its centre,
    less where the image is too small, and moved (not cut) to stay inside it. Left, top, right,
    bottom, inclusive. As Silent-Face-Anti-Spoofing's CropImage does it."""
    x, y, w, h = box
    w, h = max(w, 1.0), max(h, 1.0)
    scale = min((image_height - 1) / h, (image_width - 1) / w, scale)
    width, height = w * scale, h * scale
    centre_x, centre_y = x + w / 2, y + h / 2
    left, top = centre_x - width / 2, centre_y - height / 2
    right, bottom = centre_x + width / 2, centre_y + height / 2
    if left < 0:
        right, left = right - left, 0
    if top < 0:
        bottom, top = bottom - top, 0
    if right > image_width - 1:
        left, right = left - (right - image_width + 1), image_width - 1
    if bottom > image_height - 1:
        top, bottom = top - (bottom - image_height + 1), image_height - 1
    return int(left), int(top), int(right), int(bottom)


class LivenessChecker:
    """The weighted anti-spoofing score of a face, on OpenCV's DNN module (CPU)."""

    def __init__(self, models: Sequence[tuple[LivenessSpec, float, Path]]) -> None:
        total = sum(weight for _, weight, _ in models)
        if not models or total <= 0:
            raise ValueError("at least one anti-spoofing model needs a weight above 0")
        self._nets = [
            (spec, weight / total, cv2.dnn.readNetFromONNX(str(path)))
            for spec, weight, path in models
            if weight > 0
        ]
        self.weights: dict[str, float] = {spec.name: share for spec, share, _ in self._nets}
        self._lock = threading.Lock()  # OpenCV nets are not thread-safe

    def describe(self) -> str:
        """``"MiniFASNetV2 25% + MiniFASNetV1SE 75%"``; just the title for a single model."""
        if len(self._nets) == 1:
            return self._nets[0][0].title
        return " + ".join(f"{spec.title} {round(share * 100)}%" for spec, share, _ in self._nets)

    def score(self, image: np.ndarray, box: Sequence[float]) -> float:
        """How likely the face in `box` (x, y, width, height; YuNet's) is a real one, 0..1."""
        height, width = image.shape[:2]
        trained = training_box(box)
        total = 0.0
        with self._lock:
            for spec, share, net in self._nets:
                left, top, right, bottom = surroundings(width, height, trained, spec.scale)
                crop = image[top : bottom + 1, left : right + 1]
                if crop.size == 0:
                    return 0.0
                net.setInput(
                    cv2.dnn.blobFromImage(crop, 1.0, (spec.size, spec.size), (0, 0, 0), False)
                )
                total += share * float(net.forward()[0][REAL])
        return total


def load_checker(
    models_dir: Path, weights: Mapping[str, float]
) -> tuple[LivenessChecker | None, list[str]]:
    """The checker for the weighted models whose files are in `models_dir`, and the files that
    are missing. None when no weighted model is there (or none is weighted: turned off)."""
    chosen = [(LIVENESS_MODELS[name], w) for name, w in weights.items() if w > 0]
    present = [(spec, w, models_dir / spec.file) for spec, w in chosen]
    missing = [str(path) for _, _, path in present if not path.is_file()]
    present = [entry for entry in present if entry[2].is_file()]
    return (LivenessChecker(present) if present else None), missing
