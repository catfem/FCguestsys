"""Unrecognised faces saved at the kiosk.

When the kiosk asks someone it does not recognise "guest or team member?", it saves that face
once, so mentors can see who came in without registering. The same face seen again updates the
saved one instead of adding another. Registering - at the kiosk or in the admin panel - can then
use the saved photos, so nobody has to point the camera at the right person in a crowd.
Unregistered faces are deleted after FC_UNKNOWN_RETENTION_DAYS.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import decode_image, encode_jpeg
from app.models import (
    AccessEvent,
    Direction,
    Person,
    PersonStatus,
    PersonType,
    UnknownFace,
    UnknownSample,
    utcnow,
)
from app.schemas import CaptureSuggestion, PersonFields, UnknownFaceOut
from app.services.errors import NotFoundError
from app.services.people import PeopleService

# The kiosk can show and register a saved face for this long after it last saw it.
KIOSK_WINDOW = timedelta(minutes=30)
MAX_SAMPLES = 5
# A later sighting adds a sample only if it looks this different (cosine similarity below),
# so the samples cover a few angles instead of five copies of one frame.
NEW_ANGLE_BELOW = 0.92
EVENT_REASON = "Face not on file; photo saved as an unregistered face."
# Suggest the closest registered person down to this far below the match threshold: close
# enough to be worth a look, not close enough for the kiosk to have recognised them. With SFace
# and MobileFaceNet weighed together, about half of all strangers come this close to someone on
# file (as with SFace alone 0.15 below), while 3 in 4 missed registered people are suggested.
SUGGEST_MARGIN = 0.12


def event_label(unknown_id: int) -> str:
    """Name used in the access log for an unregistered face (the UI translates it)."""
    return f"Unregistered #{unknown_id}"


class CaptureService:
    def __init__(self, db: Session, faces: FaceService, settings: Settings) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings

    # ------------------------------------------------------------------ index
    def reload_index(self) -> None:
        samples = list(
            self.db.scalars(select(UnknownSample).options(defer(UnknownSample.thumbnail)))
        )
        vectors = self.faces.sample_vectors(samples)
        self.db.commit()  # keeps the embeddings just computed for them, if any
        self.faces.unknown_index.bulk_load(
            (sample.id, sample.unknown_face_id, vector)
            for sample, vector in zip(samples, vectors, strict=True)
        )

    # ---------------------------------------------------------------- capture
    def capture(
        self,
        face: DetectedFace,
        now: datetime | None = None,
        camera: str | None = None,
        log: bool = True,
    ) -> tuple[UnknownFace, bool]:
        """Save an unrecognised face, or update it if this face was saved before.

        Returns the saved face and whether it is new. Every capture is also logged as a refused
        entry, so the access log shows when an unregistered person came in (and, from a kiosk
        with several cameras, at which one). `log=False`: the caller has its event already (a
        sign-in marked as the wrong person, services/corrections.py).
        """
        now = now or utcnow()
        match = self.faces.unknown_index.search(face.embedding, self.faces.match_threshold)
        unknown = self.db.get(UnknownFace, match.person_id) if match else None
        created = unknown is None
        new_sample = None
        if unknown is None:
            unknown = UnknownFace(token=secrets.token_hex(16), first_seen_at=now, last_seen_at=now)
            self.db.add(unknown)
            self.db.flush()
            new_sample = self._add_sample(unknown, face)
        else:
            unknown.last_seen_at = now
            unknown.sightings = (unknown.sightings or 0) + 1
            if unknown.sample_count < MAX_SAMPLES and match.similarity < NEW_ANGLE_BELOW:
                new_sample = self._add_sample(unknown, face)
        if log:
            self._log(unknown, camera, now)
        self.db.commit()
        if new_sample is not None:
            self.faces.unknown_index.add(new_sample.id, unknown.id, face.embedding)
        return unknown, created

    def _log(self, unknown: UnknownFace, camera: str | None, now: datetime) -> None:
        self.db.add(
            AccessEvent(
                person_id=None,
                person_name=event_label(unknown.id),
                person_type=PersonType.GUEST,
                direction=Direction.IN,
                granted=False,
                reason=EVENT_REASON,
                reason_code="unregistered",
                camera=camera,
                created_at=now,
            )
        )

    def _add_sample(self, unknown: UnknownFace, face: DetectedFace) -> UnknownSample:
        sample = UnknownSample(
            face=unknown,
            **self.faces.columns(face.embedding),
            thumbnail=encode_jpeg(face.thumbnail),
            detection_score=face.score,
        )
        self.db.add(sample)
        self.db.flush()
        return sample

    # ----------------------------------------------------------------- lookup
    def get(self, unknown_id: int) -> UnknownFace:
        unknown = self.db.get(UnknownFace, unknown_id)
        if unknown is None:
            raise NotFoundError("This unregistered face no longer exists.", "capture_not_found")
        return unknown

    def get_for_kiosk(self, token: str, now: datetime | None = None) -> UnknownFace:
        """A face the kiosk saved recently. Older ones are only reachable from the admin panel."""
        now = now or utcnow()
        unknown = self.db.scalar(select(UnknownFace).where(UnknownFace.token == token))
        if unknown is None or now - unknown.last_seen_at > KIOSK_WINDOW:
            raise NotFoundError("This saved photo is no longer available.", "capture_not_found")
        return unknown

    @staticmethod
    def photo(unknown: UnknownFace) -> bytes:
        """The clearest saved photo (highest detector confidence)."""
        best = max(unknown.samples, key=lambda s: s.detection_score, default=None)
        if best is None:
            raise NotFoundError("No photo was saved for this face.", "capture_not_found")
        return best.thumbnail

    def list(self, since: datetime | None = None, limit: int = 200) -> list[UnknownFace]:
        stmt = select(UnknownFace).order_by(UnknownFace.last_seen_at.desc()).limit(limit)
        if since is not None:
            stmt = stmt.where(UnknownFace.last_seen_at >= since)
        return list(self.db.scalars(stmt))

    def list_with_suggestions(self) -> list[UnknownFaceOut]:
        """The saved faces, each with the registered person it looks most like, if anyone."""
        return [
            UnknownFaceOut.model_validate(unknown).model_copy(
                update={"suggestion": self.suggestion(unknown)}
            )
            for unknown in self.list()
        ]

    def suggestion(self, unknown: UnknownFace) -> CaptureSuggestion | None:
        """Who this face may be: the kiosk can miss someone at a new angle or in poor light."""
        floor = max(0.0, self.faces.match_threshold - SUGGEST_MARGIN)
        matches = [
            match
            for sample in unknown.samples
            if (match := self.faces.index.search(self.faces.sample_vector(sample), floor))
        ]
        best = max(matches, key=lambda m: m.similarity, default=None)
        person = self.db.get(Person, best.person_id) if best else None
        if person is None:
            return None
        return CaptureSuggestion(
            person_id=person.id, full_name=person.full_name, similarity=round(best.similarity, 3)
        )

    # --------------------------------------------------------------- register
    def register(
        self,
        unknown: UnknownFace,
        fields: PersonFields,
        person_type: PersonType,
        status: PersonStatus = PersonStatus.ACTIVE,
        valid_until: datetime | None = None,
    ) -> tuple[Person, int]:
        """Create a person from the saved photos, then forget the unregistered face."""
        detected = self._detected(unknown)
        person, saved = PeopleService(self.db, self.faces, self.settings).enroll_detected(
            fields,
            person_type,
            detected,
            status=status,
            valid_until=valid_until,
        )
        self._move_events(unknown, person)
        self._forget(unknown)
        return person, saved

    def assign(
        self, unknown: UnknownFace, person_id: int, anyway: bool = False
    ) -> tuple[Person, int]:
        """This saved face is someone already registered, whom the kiosk did not recognise:
        its photos become more samples of theirs (so the kiosk knows them from that angle
        next time), its visits move to them in the log, and the saved face is forgotten.
        `anyway`: a mentor confirmed it is them although it looks like someone else."""
        people = PeopleService(self.db, self.faces, self.settings)
        person = people.get(person_id)
        detected = self._detected(unknown)
        samples = people.add_detected(person, detected, anyway=anyway)
        self._move_events(unknown, person)
        self.faces.unknown_index.remove_person(unknown.id)
        self.db.delete(unknown)
        self.db.commit()
        people.index_samples(samples)
        return person, len(samples)

    def _detected(self, unknown: UnknownFace) -> list[DetectedFace]:
        detected = [
            DetectedFace(
                box=(0, 0, 0, 0),
                score=sample.detection_score,
                embedding=self.faces.sample_vector(sample),
                thumbnail=decode_image(sample.thumbnail),
            )
            for sample in unknown.samples
        ]
        if not detected:
            raise NotFoundError("No photo was saved for this face.", "capture_not_found")
        return detected

    def _move_events(self, unknown: UnknownFace, person: Person) -> None:
        """Their earlier "not on file" visits, and sign-ins the kiosk gave someone else's name
        (marked wrong), now belong to them in the access log."""
        self.db.execute(
            update(AccessEvent)
            .where(
                AccessEvent.person_id.is_(None),
                AccessEvent.reason_code.in_(("unregistered", "wrong_person")),
                AccessEvent.person_name == event_label(unknown.id),
            )
            .values(person_id=person.id, person_name=person.full_name)
        )

    # ----------------------------------------------------------------- delete
    def delete(self, unknown_id: int) -> None:
        self._forget(self.get(unknown_id))

    def purge(self, now: datetime | None = None) -> int:
        """Delete unregistered faces not seen for FC_UNKNOWN_RETENTION_DAYS."""
        now = now or utcnow()
        cutoff = now - timedelta(days=self.settings.unknown_retention_days)
        stale = list(self.db.scalars(select(UnknownFace).where(UnknownFace.last_seen_at < cutoff)))
        for unknown in stale:
            self.faces.unknown_index.remove_person(unknown.id)
            self.db.delete(unknown)
        if stale:
            self.db.commit()
        return len(stale)

    def _forget(self, unknown: UnknownFace) -> None:
        self.faces.unknown_index.remove_person(unknown.id)
        self.db.delete(unknown)
        self.db.commit()
