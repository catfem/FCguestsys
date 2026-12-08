"""In-memory nearest-neighbour index over face embeddings.

Similarity is the cosine of the embeddings, or with several recognition models their weighted,
calibrated combination (recognizers.Fusion).

Each sample is either registered (photos people or admins added) or learned (frames the kiosk
kept, services/learning.py). Registered photos are the ground truth of who someone is: learning
is checked against them, and a learned sample that looks more like someone else's registered
photos than its own person's is found by `misplaced_learned`.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from app.core.recognizers import Fusion

# Registered photos compared this many at a time when looking for look-alikes (memory).
LOOKALIKE_CHUNK = 1024


@dataclass(frozen=True, slots=True)
class Match:
    person_id: int
    similarity: float
    # The best similarity among everyone else's samples (-1 when nobody else is on file)...
    runner_up: float = -1.0
    # ...and whose samples those are.
    runner_up_id: int | None = None

    @property
    def gap(self) -> float:
        """How far this person is ahead of everyone else."""
        return self.similarity - self.runner_up


@dataclass(frozen=True, slots=True)
class Misplaced:
    """A learned sample that looks more like another person's registered photos."""

    sample_id: int
    person_id: int  # whose sample it is
    like_person_id: int  # whose registered photos it looks like
    similarity: float  # to those photos
    own_similarity: float  # to its own person's registered photos (-1 when they have none)


class FaceIndex:
    """Keeps every enrolled face sample in a matrix for fast brute-force search.

    Brute force over normalised vectors is a single matrix-vector product and comfortably
    handles tens of thousands of samples; swap for FAISS/pgvector if you need more.
    """

    def __init__(self, fusion: Fusion | None = None) -> None:
        self.fusion = fusion or Fusion()
        self._lock = threading.RLock()
        # sample_id -> (person_id, vector, learned)
        self._entries: dict[int, tuple[int, np.ndarray, bool]] = {}
        self._matrix: np.ndarray | None = None
        self._person_ids: np.ndarray | None = None
        self._learned: np.ndarray | None = None
        self._lookalikes: dict[int, float] | None = None

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def person_count(self) -> int:
        with self._lock:
            return len({entry[0] for entry in self._entries.values()})

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._invalidate()

    def add(
        self, sample_id: int, person_id: int, embedding: np.ndarray, learned: bool = False
    ) -> None:
        with self._lock:
            vector = np.asarray(embedding, dtype=np.float32)
            self._entries[sample_id] = (person_id, vector, learned)
            self._invalidate()

    def bulk_load(
        self, rows: Iterable[tuple[int, int, np.ndarray] | tuple[int, int, np.ndarray, bool]]
    ) -> None:
        """(sample id, person id, embedding[, learned]) for every sample."""
        with self._lock:
            self._entries.clear()
            for sample_id, person_id, embedding, *learned in rows:
                vector = np.asarray(embedding, dtype=np.float32)
                self._entries[sample_id] = (person_id, vector, bool(learned and learned[0]))
            self._invalidate()

    def vector(self, sample_id: int) -> np.ndarray | None:
        """A sample's embedding, if it is in the index."""
        with self._lock:
            entry = self._entries.get(sample_id)
            return entry[1] if entry else None

    def remove_sample(self, sample_id: int) -> None:
        with self._lock:
            if self._entries.pop(sample_id, None) is not None:
                self._invalidate()

    def remove_person(self, person_id: int) -> None:
        with self._lock:
            stale = [sid for sid, entry in self._entries.items() if entry[0] == person_id]
            for sid in stale:
                del self._entries[sid]
            if stale:
                self._invalidate()

    def search(
        self, embedding: np.ndarray, threshold: float, registered_only: bool = False
    ) -> Match | None:
        """The best-matching person if their similarity reaches ``threshold``, with how close
        the next person came. `registered_only`: compare with registered photos only."""
        with self._lock:
            if not self._entries:
                return None
            matrix, person_ids, learned = self._build()
            scores = self.fusion.scores(matrix, embedding)
            if registered_only:
                if learned.all():
                    return None
                scores = np.where(learned, -np.inf, scores)
            best = int(np.argmax(scores))
            similarity = float(scores[best])
            if similarity < threshold:
                return None
            others = np.where(person_ids != person_ids[best], scores, -np.inf)
            second = int(np.argmax(others))
            runner_up = float(others[second])
            found = np.isfinite(runner_up)
            return Match(
                person_id=int(person_ids[best]),
                similarity=similarity,
                runner_up=runner_up if found else -1.0,
                runner_up_id=int(person_ids[second]) if found else None,
            )

    def lookalike(self, person_id: int) -> float:
        """How alike this person's registered photos are to the closest other person's (the
        best similarity between any two of them; -1 when either has none).

        Two people whose own photos already score near the match threshold (siblings, people
        who look alike) are the ones the kiosk confuses; FaceService asks more of a match with
        them. Worked out for everyone at once and kept until the photos change."""
        with self._lock:
            if self._lookalikes is None:
                self._lookalikes = self._all_lookalikes()
            return self._lookalikes.get(person_id, -1.0)

    def _all_lookalikes(self) -> dict[int, float]:
        if not self._entries:
            return {}
        matrix, person_ids, learned = self._build()
        registered = ~learned
        prepared, owners = matrix[registered], person_ids[registered]
        if len(set(owners.tolist())) < 2:
            return {}
        vectors = np.vstack([entry[1] for entry in self._entries.values()])[registered]
        best: dict[int, float] = {}
        for start in range(0, len(vectors), LOOKALIKE_CHUNK):
            rows = slice(start, start + LOOKALIKE_CHUNK)
            scores = self.fusion.offset + vectors[rows] @ prepared.T  # these photos x all
            scores[owners[rows, None] == owners[None, :]] = -np.inf  # not their own photos
            for owner, score in zip(owners[rows], scores.max(axis=1), strict=True):
                if np.isfinite(score) and score > best.get(int(owner), -1.0):
                    best[int(owner)] = float(score)
        return best

    def runner_up(self, embedding: np.ndarray, person_id: int) -> float:
        """The best similarity among everyone else's samples (-1 when nobody else is on file)."""
        with self._lock:
            if not self._entries:
                return -1.0
            matrix, person_ids, _ = self._build()
            others = person_ids != person_id
            if not others.any():
                return -1.0
            return float(self.fusion.scores(matrix[others], embedding).max())

    def misplaced_learned(self, threshold: float, gap: float) -> list[Misplaced]:
        """Learned samples that look like someone else: another person's registered photos
        match them at least `threshold`, and `gap` better than their own person's do. The
        kiosk took that person's face for their own once, and kept it."""
        with self._lock:
            if not self._entries:
                return []
            matrix, person_ids, learned = self._build()
            if not learned.any() or learned.all():
                return []
            registered, owners = matrix[~learned], person_ids[~learned]
            vectors = np.vstack([entry[1] for entry in self._entries.values()])[learned]
            sample_ids = np.array(list(self._entries), dtype=np.int64)[learned]
            scores = self.fusion.offset + vectors @ registered.T  # learned x registered
            found = []
            for row, sample_id, person_id in zip(
                scores, sample_ids, person_ids[learned], strict=True
            ):
                own = owners == person_id
                own_best = float(row[own].max()) if own.any() else -1.0
                other = np.where(own, -np.inf, row)
                best = int(np.argmax(other))
                similarity = float(other[best])
                if np.isfinite(similarity) and similarity >= max(threshold, own_best + gap):
                    found.append(
                        Misplaced(
                            sample_id=int(sample_id),
                            person_id=int(person_id),
                            like_person_id=int(owners[best]),
                            similarity=similarity,
                            own_similarity=own_best,
                        )
                    )
            return found

    def _invalidate(self) -> None:
        self._matrix = None
        self._person_ids = None
        self._learned = None
        self._lookalikes = None

    def _build(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The `prepare`d matrix (one row per sample, in the order of _entries), each row's
        person, and whether each row was learned."""
        if self._matrix is None or self._person_ids is None or self._learned is None:
            values = list(self._entries.values())
            self._person_ids = np.array([entry[0] for entry in values], dtype=np.int64)
            self._learned = np.array([entry[2] for entry in values], dtype=bool)
            self._matrix = self.fusion.prepare(np.vstack([entry[1] for entry in values]))
        return self._matrix, self._person_ids, self._learned
