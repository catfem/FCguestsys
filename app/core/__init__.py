"""Face recognition core: detection, embedding and matching.

The core is framework-agnostic: it knows nothing about HTTP or the database.
"""

from app.core.engine import (
    DetectedFace,
    FaceEngine,
    FaceLocation,
    ModelsNotFoundError,
    OpenCVFaceEngine,
)
from app.core.index import FaceIndex, Match
from app.core.service import FaceService

__all__ = [
    "DetectedFace",
    "FaceEngine",
    "FaceIndex",
    "FaceLocation",
    "FaceService",
    "Match",
    "ModelsNotFoundError",
    "OpenCVFaceEngine",
]
