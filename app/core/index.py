"""In-memory nearest-neighbour index over face embeddings.

Similarity is the cosine of the embeddings, or with several recognition models their weighted,
calibrated combination (recognizers.Fusion).
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from app.core.recognizers import Fusion


@dataclass(frozen=True, slots=True)
class Match:
    person_id: int
    similarity: float


class FaceIndex:
    """Keeps every enrolled face sample in a matrix for fast brute-force search.

    Brute force over normalised vectors is a single matrix-vector product and comfortably
    handles tens of thousands of samples; swap for FAISS/pgvector if you need more.
    """

    def __init__(self, fusion: Fusion | None = None) -> None:
        self.fusion = fusion or Fusion()
        self._lock = threading.RLock()
        self._entries: dict[int, tuple[int, np.ndarray]] = {}  # sample_id -> (person_id, vector)
        self._matrix: np.ndarray | None = None
        self._person_ids: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def person_count(self) -> int:
        with self._lock:
            return len({pid for pid, _ in self._entries.values()})

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._invalidate()

    def add(self, sample_id: int, person_id: int, embedding: np.ndarray) -> None:
        with self._lock:
            self._entries[sample_id] = (person_id, np.asarray(embedding, dtype=np.float32))
            self._invalidate()

    def bulk_load(self, rows: Iterable[tuple[int, int, np.ndarray]]) -> None:
        with self._lock:
            self._entries.clear()
            for sample_id, person_id, embedding in rows:
                self._entries[sample_id] = (person_id, np.asarray(embedding, dtype=np.float32))
            self._invalidate()

    def remove_sample(self, sample_id: int) -> None:
        with self._lock:
            if self._entries.pop(sample_id, None) is not None:
                self._invalidate()

    def remove_person(self, person_id: int) -> None:
        with self._lock:
            stale = [sid for sid, (pid, _) in self._entries.items() if pid == person_id]
            for sid in stale:
                del self._entries[sid]
            if stale:
                self._invalidate()

    def search(self, embedding: np.ndarray, threshold: float) -> Match | None:
        """Return the best-matching person if their similarity reaches ``threshold``."""
        with self._lock:
            if not self._entries:
                return None
            matrix, person_ids = self._build()
            scores = self.fusion.scores(matrix, embedding)
            best = int(np.argmax(scores))
            similarity = float(scores[best])
            if similarity < threshold:
                return None
            return Match(person_id=int(person_ids[best]), similarity=similarity)

    def runner_up(self, embedding: np.ndarray, person_id: int) -> float:
        """The best similarity among everyone else's samples (-1 when nobody else is on file)."""
        with self._lock:
            if not self._entries:
                return -1.0
            matrix, person_ids = self._build()
            others = person_ids != person_id
            if not others.any():
                return -1.0
            return float(self.fusion.scores(matrix[others], embedding).max())

    def _invalidate(self) -> None:
        self._matrix = None
        self._person_ids = None

    def _build(self) -> tuple[np.ndarray, np.ndarray]:
        if self._matrix is None or self._person_ids is None:
            values = list(self._entries.values())
            self._person_ids = np.array([pid for pid, _ in values], dtype=np.int64)
            self._matrix = self.fusion.prepare(np.vstack([vec for _, vec in values]))
        return self._matrix, self._person_ids
