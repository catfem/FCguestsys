"""Checking the kiosk's names: the face behind each sign-in, close calls, and wrong names.

The kiosk keeps the face it saw with each sign-in and sign-out (AccessPhoto, for
FC_ACCESS_PHOTO_DAYS) and who came second. Admins look through the access log, or just its close
calls, and mark a sign-in whose face is not the person named ("Not him/her"). Marking one:

* refuses the event (reason_code "wrong_person"), so it counts for nobody's hours, visits or
  points, and works out again whether the person named is in;
* forgets the face the kiosk learned from that sign-in, so the mistake does not stick;
* keeps the face as an unregistered face (when its photo is still kept), which an admin can
  then register or assign to the right person like any other: the event moves with it;
* remembers who was named (`mistaken_id`, `mistaken_name`), so the log can say how often the
  kiosk gets a name wrong.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, undefer_group

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import decode_image
from app.models import AccessEvent, AccessPhoto, Direction, FaceSample, Person, utcnow
from app.services.captures import CaptureService, event_label
from app.services.errors import InvalidInputError, NotFoundError

# A sign-in is a close call when the person named was less than this far ahead of the next
# person (or when it was marked wrong). Twice FC_MATCH_GAP's default.
CLOSE_CALL = 0.10
WRONG_PERSON = "wrong_person"
WRONG_REASON = "Marked by an admin: the kiosk named the wrong person."


def close_call_condition():
    """Access events that were close calls or marked wrong (for list filters and counts)."""
    return or_(
        AccessEvent.reason_code == WRONG_PERSON,
        and_(
            AccessEvent.runner_up_similarity.is_not(None),
            AccessEvent.similarity.is_not(None),
            AccessEvent.similarity - AccessEvent.runner_up_similarity < CLOSE_CALL,
        ),
    )


@dataclass(frozen=True, slots=True)
class Accuracy:
    days: int
    named: int  # times the kiosk named someone (signed in, out, or refused)
    wrong: int  # of which an admin marked the wrong person
    close: int  # close calls among them (marked wrong included)


class Corrections:
    def __init__(self, db: Session, faces: FaceService, settings: Settings, sightings=None) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings
        self.sightings = sightings  # access.Sightings: forget the sighting of whoever was named

    def photo(self, event_id: int) -> bytes:
        photo = self.db.get(AccessPhoto, event_id)
        if photo is None:
            raise NotFoundError("No photo is kept for this entry.", "access_photo_not_found")
        return photo.thumbnail

    def photo_ids(self, event_ids: list[int]) -> set[int]:
        """Which of these events still have their photo."""
        if not event_ids:
            return set()
        return set(
            self.db.scalars(select(AccessPhoto.event_id).where(AccessPhoto.event_id.in_(event_ids)))
        )

    def mark_wrong(self, event_id: int, by: str, now: datetime | None = None) -> AccessEvent:
        """The kiosk named the wrong person for this event (see the module docstring)."""
        now = now or utcnow()
        event = self.db.get(AccessEvent, event_id)
        if event is None:
            raise NotFoundError("This entry no longer exists.", "access_event_not_found")
        if event.source != "kiosk" or event.person_id is None or event.mistaken_name:
            raise InvalidInputError(
                "Only a face the kiosk named can be marked as the wrong person.",
                "not_a_kiosk_name",
            )
        person = self.db.get(Person, event.person_id)
        was_granted = event.granted

        unknown = None
        photo = self.db.scalar(
            select(AccessPhoto)
            .where(AccessPhoto.event_id == event.id)
            .options(undefer_group("vectors"))
        )
        if photo is not None:
            face = DetectedFace(
                box=(0, 0, 0, 0),
                score=photo.detection_score,
                embedding=self.faces.sample_vector(photo),
                thumbnail=decode_image(photo.thumbnail),
            )
            captures = CaptureService(self.db, self.faces, self.settings)
            unknown, _ = captures.capture(face, now=now, camera=event.camera, log=False)

        # The face learned from this sign-in was not theirs.
        learned = list(
            self.db.scalars(
                select(FaceSample).where(
                    FaceSample.access_event_id == event.id,
                    FaceSample.person_id == event.person_id,
                )
            )
        )
        for sample in learned:
            self.db.delete(sample)

        event.mistaken_id = event.person_id
        event.mistaken_name = event.person_name
        event.person_id = None
        event.person_name = event_label(unknown.id) if unknown else event.person_name
        event.granted = False
        event.reason_code = WRONG_PERSON
        event.reason = WRONG_REASON
        event.corrected_by = by
        event.corrected_at = now
        self.db.flush()
        if person is not None and was_granted:
            self._recount_presence(person)
        self.db.commit()

        for sample in learned:
            self.faces.index.remove_sample(sample.id)
        if self.sightings is not None and event.mistaken_id is not None:
            self.sightings.forget(event.mistaken_id)
        return event

    def _recount_presence(self, person: Person) -> None:
        """In or out by their latest remaining entry or exit (out with none)."""
        last = self.db.scalar(
            select(AccessEvent)
            .where(AccessEvent.person_id == person.id, AccessEvent.granted.is_(True))
            .order_by(AccessEvent.created_at.desc(), AccessEvent.id.desc())
            .limit(1)
        )
        person.is_inside = last is not None and last.direction == Direction.IN

    def accuracy(self, days: int = 30, now: datetime | None = None) -> Accuracy:
        """How often the kiosk named someone in the last `days`, how often an admin marked it
        wrong, and how many were close calls."""
        now = now or utcnow()
        named = and_(
            AccessEvent.source == "kiosk",
            AccessEvent.created_at >= now - timedelta(days=days),
            or_(AccessEvent.mistaken_id.is_not(None), AccessEvent.similarity.is_not(None)),
        )

        def count(*conditions) -> int:
            query = select(func.count(AccessEvent.id)).where(named, *conditions)
            return self.db.scalar(query) or 0

        return Accuracy(
            days=days,
            named=count(),
            wrong=count(AccessEvent.reason_code == WRONG_PERSON),
            close=count(close_call_condition()),
        )


def purge_photos(db: Session, settings: Settings, now: datetime | None = None) -> int:
    """Delete the faces kept with access events after FC_ACCESS_PHOTO_DAYS."""
    now = now or utcnow()
    cutoff = now - timedelta(days=settings.access_photo_days)
    result = db.execute(delete(AccessPhoto).where(AccessPhoto.created_at < cutoff))
    db.commit()
    return result.rowcount or 0
