"""Unrecognised faces saved at the kiosk.

When the kiosk asks someone it does not recognise "guest or team member?", it saves that face
once, so mentors can see who came in without registering. The same face seen again updates the
saved one instead of adding another. Registering - at the kiosk or in the admin panel - can then
use the saved photos, so nobody has to point the camera at the right person in a crowd.
Unregistered faces are deleted after FC_UNKNOWN_RETENTION_DAYS.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import decode_image, embedding_from_bytes, embedding_to_bytes, encode_jpeg
from app.models import (
    AccessEvent,
    Clearance,
    Direction,
    Person,
    PersonStatus,
    PersonType,
    UnknownFace,
    UnknownSample,
    utcnow,
)
from app.schemas import PersonFields
from app.services.errors import NotFoundError
from app.services.people import PeopleService

# The kiosk can show and register a saved face for this long after it last saw it.
KIOSK_WINDOW = timedelta(minutes=30)
MAX_SAMPLES = 5
# A later sighting adds a sample only if it looks this different (cosine similarity below),
# so the samples cover a few angles instead of five copies of one frame.
NEW_ANGLE_BELOW = 0.92
EVENT_REASON = "Face not on file; photo saved as an unregistered face."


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
        rows = self.db.execute(
            select(UnknownSample.id, UnknownSample.unknown_face_id, UnknownSample.embedding)
        )
        self.faces.unknown_index.bulk_load(
            (sample_id, face_id, embedding_from_bytes(blob)) for sample_id, face_id, blob in rows
        )

    # ---------------------------------------------------------------- capture
    def capture(self, face: DetectedFace, now: datetime | None = None) -> tuple[UnknownFace, bool]:
        """Save an unrecognised face, or update it if this face was saved before.

        Returns the saved face and whether it is new. Every capture is also logged as a refused
        entry, so the access log shows when an unregistered person came in.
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
        self.db.add(
            AccessEvent(
                person_id=None,
                person_name=event_label(unknown.id),
                person_type=PersonType.GUEST,
                direction=Direction.IN,
                granted=False,
                reason=EVENT_REASON,
                reason_code="unregistered",
                created_at=now,
            )
        )
        self.db.commit()
        if new_sample is not None:
            self.faces.unknown_index.add(new_sample.id, unknown.id, face.embedding)
        return unknown, created

    def _add_sample(self, unknown: UnknownFace, face: DetectedFace) -> UnknownSample:
        sample = UnknownSample(
            face=unknown,
            embedding=embedding_to_bytes(face.embedding),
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

    # --------------------------------------------------------------- register
    def register(
        self,
        unknown: UnknownFace,
        fields: PersonFields,
        person_type: PersonType,
        status: PersonStatus = PersonStatus.ACTIVE,
        valid_until: datetime | None = None,
        clearances: Sequence[Clearance] = (),
    ) -> tuple[Person, int]:
        """Create a person from the saved photos, then forget the unregistered face."""
        detected = [
            DetectedFace(
                box=(0, 0, 0, 0),
                score=sample.detection_score,
                embedding=embedding_from_bytes(sample.embedding),
                thumbnail=decode_image(sample.thumbnail),
            )
            for sample in unknown.samples
        ]
        if not detected:
            raise NotFoundError("No photo was saved for this face.", "capture_not_found")
        person, saved = PeopleService(self.db, self.faces, self.settings).enroll_detected(
            fields,
            person_type,
            detected,
            status=status,
            valid_until=valid_until,
            clearances=clearances,
        )
        # Their earlier "not on file" visits now belong to them in the access log.
        self.db.execute(
            update(AccessEvent)
            .where(
                AccessEvent.person_id.is_(None),
                AccessEvent.reason_code == "unregistered",
                AccessEvent.person_name == event_label(unknown.id),
            )
            .values(person_id=person.id, person_name=person.full_name)
        )
        self._forget(unknown)
        return person, saved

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
