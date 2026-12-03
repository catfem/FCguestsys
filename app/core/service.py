"""High-level face operations used by the application services."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from app.core.engine import DetectedFace, FaceEngine, FaceLocation
from app.core.imaging import decode_image
from app.core.index import FaceIndex, Match


@dataclass(frozen=True, slots=True)
class Identification:
    face: DetectedFace | None
    match: Match | None
    image_size: tuple[int, int]  # width, height


class FaceService:
    def __init__(
        self,
        engine: FaceEngine,
        match_threshold: float,
        min_face_size: int = 0,
        max_image_side: int | None = None,
    ) -> None:
        self.engine = engine
        self.index = FaceIndex()  # registered people: entry id = sample id, "person" = person id
        # Unrecognised faces saved at the kiosk: entry id = unknown sample id, "person" = its
        # unknown face id. Keeps the same stranger from being saved twice.
        self.unknown_index = FaceIndex()
        self.match_threshold = match_threshold
        self.min_face_size = min_face_size
        self.max_image_side = max_image_side

    def load_image(self, data: bytes) -> np.ndarray:
        return decode_image(data, self.max_image_side)

    def primary_face(self, image: np.ndarray) -> DetectedFace | None:
        """The largest face that is big enough to be reliable, if any."""
        faces = [f for f in self.engine.analyze(image) if f.box[2] >= self.min_face_size]
        return max(faces, key=lambda f: f.area, default=None)

    def locate(self, data: bytes) -> tuple[list[FaceLocation], tuple[int, int]]:
        """Where the faces are, largest first, and the image size. Detection only."""
        image = self.load_image(data)
        height, width = image.shape[:2]
        locate = getattr(self.engine, "locate", None)
        if callable(locate):
            faces = list(locate(image))
        else:
            faces = [FaceLocation(f.box, f.score) for f in self.engine.analyze(image)]
        faces.sort(key=lambda f: f.box[2] * f.box[3], reverse=True)
        return faces, (width, height)

    def identify_all(self, data: bytes, limit: int) -> list[Identification]:
        """Every face big enough to be reliable (up to `limit`, largest first) and who it is.

        One person is one face: when two faces match the same person (say, someone holding up
        a photo of themselves), only the better match is kept.
        """
        image = self.load_image(data)
        height, width = image.shape[:2]
        faces = [f for f in self.engine.analyze(image) if f.box[2] >= self.min_face_size]
        faces = sorted(faces, key=lambda f: f.area, reverse=True)[:limit]
        found = [(face, self.index.search(face.embedding, self.match_threshold)) for face in faces]
        best: dict[int, DetectedFace] = {}
        for face, match in sorted(found, key=lambda pair: -(pair[1].similarity if pair[1] else 0)):
            if match and match.person_id not in best:
                best[match.person_id] = face
        return [
            Identification(face=face, match=match, image_size=(width, height))
            for face, match in found
            if match is None or best[match.person_id] is face
        ]

    def identify(self, data: bytes) -> Identification:
        image = self.load_image(data)
        height, width = image.shape[:2]
        face = self.primary_face(image)
        match = self.index.search(face.embedding, self.match_threshold) if face else None
        return Identification(face=face, match=match, image_size=(width, height))

    def find_existing(self, embeddings: Iterable[np.ndarray]) -> Match | None:
        """Best match among several embeddings — used to block duplicate registrations."""
        matches = [m for e in embeddings if (m := self.index.search(e, self.match_threshold))]
        return max(matches, key=lambda m: m.similarity, default=None)
