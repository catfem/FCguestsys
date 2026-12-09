"""High-level face operations used by the application services."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from app.core.engine import DetectedFace, FaceEngine, FaceLocation
from app.core.imaging import decode_image, embedding_from_bytes
from app.core.index import FaceIndex, Match
from app.core.recognizers import (
    DEFAULT_WEIGHTS,
    MODELS,
    Fusion,
    ModelSpec,
    parse_weights,
    weights_for,
)

logger = logging.getLogger(__name__)

# Look-alikes: two people whose registered photos are at least this close to each other (0.10
# under the match threshold: 0.40 with the default 0.50, where SFace alone would already call
# them the same person) are the pairs the kiosk mixes up. Naming either of them takes a match
# LOOKALIKE_EXTRA above the threshold and LOOKALIKE_GAP ahead of everyone else, instead of
# the threshold and FC_MATCH_GAP. Anything less is "unsure": not named, and the kiosk looks again.
LOOKALIKE_BELOW = 0.10
LOOKALIKE_EXTRA = 0.05
LOOKALIKE_GAP = 0.10


@dataclass(frozen=True, slots=True)
class Identification:
    face: DetectedFace | None
    match: Match | None
    image_size: tuple[int, int]  # width, height
    # How likely the face is a real one rather than a photo or a screen, 0..1 (liveness.py);
    # None when anti-spoofing is off.
    liveness: float | None = None
    # The face matched someone, but another person came within the match gap, or it is one of
    # a pair of look-alikes and the match was not clear enough (FaceService.clear_enough): too
    # close to call, so `match` is None and this is what it would have been.
    unsure: Match | None = None


class LivenessScorer(Protocol):
    """Anti-spoofing (app/core/liveness.py): LivenessChecker, or a fake in tests."""

    def describe(self) -> str: ...

    def score(self, image: np.ndarray, box: Sequence[float]) -> float: ...


class SavedFace(Protocol):
    """A face kept in the database (FaceSample, UnknownSample)."""

    embedding: bytes  # the base model's block
    extra_embeddings: bytes | None  # the other models' blocks...
    extra_models: str | None  # ...and which models those are: "mobilefacenet"
    thumbnail: bytes  # the aligned face, JPEG


class FaceService:
    def __init__(
        self,
        engine: FaceEngine,
        match_threshold: float,
        min_face_size: int = 0,
        max_image_side: int | None = None,
        weights: Mapping[str, float] | None = None,
        liveness: LivenessScorer | None = None,
        liveness_threshold: float = 0.5,
        match_gap: float = 0.0,
    ) -> None:
        """`weights`: how much each of the engine's recognition models counts (FC_FACE_MODELS);
        see recognizers.py. `liveness`: tells real faces from photos and screens (None: off),
        with `liveness_threshold` the score below which a face is taken for one. `match_gap`:
        how far the best person must be ahead of the next to be named (FC_MATCH_GAP)."""
        self.engine = engine
        self.liveness = liveness
        self.liveness_threshold = liveness_threshold
        # The recognition models behind each block of an embedding; none for a plain engine.
        self.models: tuple[ModelSpec, ...] = tuple(getattr(engine, "models", ()) or ())
        if weights is None:
            weights = parse_weights(DEFAULT_WEIGHTS)
        self.fusion = Fusion(list(zip(self.models, weights_for(self.models, weights), strict=True)))
        self._extra_models = "+".join(model.name for model in self.models[1:]) or None
        self.index = FaceIndex(self.fusion)  # registered people: id = sample id, "person" = person
        # Unrecognised faces saved at the kiosk: entry id = unknown sample id, "person" = its
        # unknown face id. Keeps the same stranger from being saved twice.
        self.unknown_index = FaceIndex(self.fusion)
        self.match_threshold = match_threshold
        self.match_gap = match_gap
        self.min_face_size = min_face_size
        self.max_image_side = max_image_side

    @property
    def description(self) -> str:
        """The engine and its models' weights, for the System page."""
        if not self.models:
            return self.engine.name
        detector = getattr(self.engine, "detector", self.engine.name)
        return f"{detector} + {self.fusion.describe()}"

    @property
    def liveness_description(self) -> str | None:
        """The anti-spoofing models' weights, for the System page; None when it is off."""
        return self.liveness.describe() if self.liveness else None

    def is_live(self, score: float | None) -> bool:
        """Whether a liveness score passes (always, with anti-spoofing off)."""
        return score is None or score >= self.liveness_threshold

    def liveness_of(self, image: np.ndarray, face: DetectedFace) -> float | None:
        return self.liveness.score(image, face.box) if self.liveness else None

    def liveness_of_images(self, images: Sequence[bytes]) -> float | None:
        """The average liveness of the main face in each image (kiosk registration photos);
        None with anti-spoofing off or no face found."""
        if not self.liveness:
            return None
        scores = []
        for data in images:
            try:
                image = self.load_image(data)
            except ValueError:
                continue
            if face := self.primary_face(image):
                scores.append(self.liveness.score(image, face.box))
        return sum(scores) / len(scores) if scores else None

    def similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        return self.fusion.similarity(a, b)

    def load_image(self, data: bytes) -> np.ndarray:
        return decode_image(data, self.max_image_side)

    def analyze(self, image: np.ndarray) -> list[DetectedFace]:
        """Every face big enough to be reliable."""
        faces = self.engine.analyze(image, min_width=self.min_face_size)
        return [f for f in faces if f.box[2] >= self.min_face_size]

    def primary_face(self, image: np.ndarray) -> DetectedFace | None:
        """The largest face that is big enough to be reliable, if any."""
        return max(self.analyze(image), key=lambda f: f.area, default=None)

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
        a photo of themselves), only the better match is kept. A face that matches two people
        almost equally (within `match_gap`) is named neither: it is `unsure`.
        """
        image = self.load_image(data)
        height, width = image.shape[:2]
        faces = sorted(self.analyze(image), key=lambda f: f.area, reverse=True)[:limit]
        found: list[tuple[DetectedFace, Match | None]] = []
        unsure: dict[int, Match] = {}
        for face in faces:
            match = self.index.search(face.embedding, self.match_threshold)
            if match and not self.clear_enough(match):
                unsure[id(face)] = match
                match = None
            found.append((face, match))
        best: dict[int, DetectedFace] = {}
        for face, match in sorted(found, key=lambda pair: -(pair[1].similarity if pair[1] else 0)):
            if match and match.person_id not in best:
                best[match.person_id] = face
        return [
            Identification(
                face=face,
                match=match,
                image_size=(width, height),
                liveness=self.liveness_of(image, face),
                unsure=unsure.get(id(face)),
            )
            for face, match in found
            if match is None or best[match.person_id] is face
        ]

    def is_lookalike(self, person_id: int) -> bool:
        """Whether someone else's registered photos come close to this person's."""
        return self.index.lookalike(person_id) >= self.match_threshold - LOOKALIKE_BELOW

    def clear_enough(self, match: Match) -> bool:
        """Whether a match (at least the threshold) is clear enough to name the person: ahead
        of everyone else by FC_MATCH_GAP, and for a look-alike, LOOKALIKE_EXTRA above the
        threshold and LOOKALIKE_GAP ahead."""
        if match.gap < self.match_gap:
            return False
        if not self.is_lookalike(match.person_id):
            return True
        return match.similarity >= self.match_threshold + LOOKALIKE_EXTRA and match.gap >= max(
            self.match_gap, LOOKALIKE_GAP
        )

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

    # ---------------------------------------------------------------- storage
    def columns(self, embedding: np.ndarray) -> dict[str, bytes | str | None]:
        """How a face's embedding is saved (FaceSample, UnknownSample): the base model's block
        in `embedding`, as always, and the other models' in `extra_embeddings`, named in
        `extra_models`. A database therefore still works with fewer models, or none extra."""
        vector = np.asarray(embedding, dtype=np.float32)
        if self._extra_models is None:
            return {"embedding": vector.tobytes(), "extra_embeddings": None, "extra_models": None}
        base = self.models[0].dim
        return {
            "embedding": vector[:base].tobytes(),
            "extra_embeddings": vector[base:].tobytes(),
            "extra_models": self._extra_models,
        }

    def sample_vector(self, sample: SavedFace) -> np.ndarray:
        return self.sample_vectors([sample])[0]

    def sample_vectors(self, samples: Sequence[SavedFace]) -> list[np.ndarray]:
        """Saved faces' embeddings for the models in use.

        A face saved before a model was turned on gets that model's block from its photo (the
        aligned face), once: the block is kept with the face, for the caller to commit.
        """
        vectors: list[np.ndarray] = []
        computed = 0
        for sample in samples:
            vector, fresh = self._vector(sample)
            vectors.append(vector)
            computed += fresh
        if computed:
            titles = " + ".join(model.title for model in self.models[1:])
            logger.info(
                "Computed %s embeddings of %d saved faces from their photos", titles, computed
            )
        return vectors

    def _vector(self, sample: SavedFace) -> tuple[np.ndarray, bool]:
        base = embedding_from_bytes(sample.embedding)
        extras = self.models[1:]
        if not extras:
            return base, False
        stored = self._stored_blocks(sample.extra_models, sample.extra_embeddings)
        if all(model.name in stored for model in extras):
            return np.concatenate([base, *(stored[model.name] for model in extras)]), False
        embed = self.engine.extra_embedding  # an engine with `models` has it
        extra = np.asarray(embed(decode_image(sample.thumbnail)), dtype=np.float32)
        sample.extra_embeddings = extra.tobytes()
        sample.extra_models = self._extra_models
        return np.concatenate([base, extra]), True

    def _stored_blocks(self, names: str | None, data: bytes | None) -> dict[str, np.ndarray]:
        """The blocks saved in `extra_embeddings`, by model name (none if they do not add up)."""
        if not names or not data:
            return {}
        known = {**MODELS, **{model.name: model for model in self.models}}
        vector = embedding_from_bytes(data)
        blocks: dict[str, np.ndarray] = {}
        start = 0
        for name in names.split("+"):
            if name not in known:
                return {}
            blocks[name] = vector[start : start + known[name].dim]
            start += known[name].dim
        return blocks if start == len(vector) else {}
