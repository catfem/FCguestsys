"""Learning faces from the kiosk camera.

Photos taken at registration rarely look the way the kiosk's own camera sees people: other
light, another angle, a cheaper lens, the dim workshop at night. So when the kiosk recognises
someone with confidence, it keeps that frame as an extra sample of theirs, and from then on
recognises them more easily in the room's own conditions. As those samples cover darker or
odder views, frames that only just matched before match well, and the next learned sample can
come from a little further out. A few rules keep it from learning a wrong face:

* only from a clear face (turned toward the camera, in focus) of someone allowed in;
* only from a confident match: at least FC_KIOSK_LEARN_SIMILARITY (0.60, and never below the
  match threshold), and RUNNER_UP_MARGIN above anyone else on file, so a look-alike is never
  learned as someone else;
* only when the photos registered for them agree: among registered photos alone (not learned
  ones), theirs are the closest, ahead of everyone else's by FC_MATCH_GAP. A learned sample
  could otherwise carry a mistake forward: once one person's face is kept as someone else's, it
  matches that face best ever after, and the kiosk keeps calling them by the other name;
* only a new look: a frame almost the same as a sample they have (ALREADY_KNOWN) adds nothing;
* at most one sample per person every FC_KIOSK_LEARN_MINUTES (5), and at most
  FC_KIOSK_LEARNED_SAMPLES (100) per person (0 turns learning off). As a new look must differ
  from every sample they have, learning slows down by itself once their usual looks are
  covered. With those full, a new look replaces the learned sample most like it, so they
  follow someone's changes (a haircut, new glasses) and keep covering different conditions
  (day and night).

Photos people or admins registered are never replaced. Admins see learned samples marked as
from the kiosk, and can remove any. A learned sample that looks more like someone else's
registered photos than its own person's is removed by itself (PeopleService.prune_learned): at
start-up, and whenever photos are added, as someone's new photos can show that a sample kept
for another person was really them.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import encode_jpeg
from app.models import FaceSample, Person, utcnow

SOURCE = "kiosk"  # FaceSample.source of a learned sample
RUNNER_UP_MARGIN = 0.15
ALREADY_KNOWN = 0.85


class LearningMemory:
    """When each person last had a sample learned (in memory, shared by every kiosk; after a
    restart, the database tells)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: dict[int, datetime] = {}

    def claim(
        self,
        person_id: int,
        now: datetime,
        last_learned: Callable[[], datetime | None],
        every: timedelta = timedelta(0),
    ) -> bool:
        """Whether a sample may be learned for this person now, the last one being at least
        `every` ago; if so, the slot is taken."""
        with self._lock:
            if person_id not in self._last:
                self._last[person_id] = last_learned() or datetime.min
            if now - self._last[person_id] < every:
                return False
            self._last[person_id] = now
            return True

    def forget(self, person_id: int) -> None:
        with self._lock:
            self._last.pop(person_id, None)


class KioskLearning:
    def __init__(
        self, db: Session, faces: FaceService, settings: Settings, memory: LearningMemory
    ) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings
        self.memory = memory

    def worth_learning(self, person_id: int, face: DetectedFace, similarity: float) -> bool:
        """The checks that need no database: clear, confident, ahead of everyone else, new,
        and their registered photos agree."""
        if self.settings.kiosk_learned_samples <= 0 or not face.clear:
            return False
        floor = max(self.settings.kiosk_learn_similarity, self.faces.match_threshold)
        if not floor <= similarity < ALREADY_KNOWN:
            return False
        runner_up = self.faces.index.runner_up(face.embedding, person_id)
        if similarity - runner_up < RUNNER_UP_MARGIN:
            return False
        anchor = self.faces.index.search(face.embedding, float("-inf"), registered_only=True)
        return (
            anchor is not None
            and anchor.person_id == person_id
            and anchor.gap >= self.faces.match_gap
        )

    def learn(
        self,
        person: Person,
        face: DetectedFace,
        similarity: float,
        now: datetime | None = None,
        event_id: int | None = None,
    ) -> FaceSample | None:
        """Keep `face` as a sample of `person` if it is worth it (see the module docstring).

        The caller has checked that `person` is allowed in. `event_id`: the sign-in it comes
        from, so marking that sign-in as the wrong person forgets this sample too. Returns the
        new sample, if any.
        """
        if not self.worth_learning(person.id, face, similarity):
            return None
        now = now or utcnow()
        every = timedelta(minutes=self.settings.kiosk_learn_minutes)
        if not self.memory.claim(person.id, now, lambda: self._last_learned(person.id), every):
            return None

        learned = [sample for sample in person.samples if sample.source == SOURCE]
        surplus = len(learned) - self.settings.kiosk_learned_samples + 1
        replaced: list[FaceSample] = []
        if surplus > 0:
            # The learned samples most like this one: the same conditions, seen again.
            def likeness(sample: FaceSample) -> float:
                vector = self.faces.index.vector(sample.id)
                if vector is None:  # not indexed (never, unless removed meanwhile)
                    vector = self.faces.sample_vector(sample)
                return self.faces.similarity(vector, face.embedding)

            learned.sort(key=likeness)
            replaced = learned[-surplus:]
            for sample in replaced:
                person.samples.remove(sample)
        sample = FaceSample(
            **self.faces.columns(face.embedding),
            thumbnail=encode_jpeg(face.thumbnail),
            detection_score=face.score,
            source=SOURCE,
            created_at=now,
            access_event_id=event_id,
        )
        person.samples.append(sample)
        self.db.commit()
        for old in replaced:
            self.faces.index.remove_sample(old.id)
        self.faces.index.add(sample.id, person.id, face.embedding, learned=True)
        return sample

    def _last_learned(self, person_id: int) -> datetime | None:
        return self.db.scalar(
            select(func.max(FaceSample.created_at)).where(
                FaceSample.person_id == person_id, FaceSample.source == SOURCE
            )
        )
