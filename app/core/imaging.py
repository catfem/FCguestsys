"""Image decoding/encoding helpers."""

from __future__ import annotations

import cv2
import numpy as np


class InvalidImageError(ValueError):
    """Raised when uploaded bytes cannot be decoded as an image."""


def decode_image(data: bytes, max_side: int | None = None) -> np.ndarray:
    """Decode encoded image bytes (JPEG/PNG/WebP...) to a BGR array, downscaling if needed."""
    if not data:
        raise InvalidImageError("Empty image")
    buffer = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise InvalidImageError("Unsupported or corrupt image")

    if max_side:
        height, width = image.shape[:2]
        scale = max_side / max(height, width)
        if scale < 1.0:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image


def encode_jpeg(image: np.ndarray, quality: int = 90) -> bytes:
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:  # pragma: no cover - only fails on invalid arrays
        raise ValueError("Could not encode image")
    return buffer.tobytes()


def embedding_to_bytes(embedding: np.ndarray) -> bytes:
    return np.asarray(embedding, dtype=np.float32).tobytes()


def embedding_from_bytes(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.float32)
