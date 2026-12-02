"""Recognition-driven access decisions and the access log."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import FaceService
from app.models import AccessEvent, Direction, Person, PersonStatus, PersonType, utcnow
from app.schemas import AccessCode, AccessResult, CaptureInfo, FaceBox, PersonPublic, ScanResult
from app.services.attendance import Attendance
from app.services.captures import CaptureService
from app.services.ledger import Points
from app.services.team import site_status

DirectionMode = Literal["auto", "in", "out"]
REGISTER_GRACE = timedelta(seconds=90)


def evaluate_access(person: Person) -> tuple[AccessCode, str | None]:
    """Return a machine-readable code plus a log-friendly reason (``None`` when granted).

    The kiosk shows its own localized copy per code; the reason is what the access log keeps.
    """
    if person.status == PersonStatus.DISABLED:
        return "disabled", "Access disabled by an administrator."
    if person.status == PersonStatus.PENDING:
        return "pending", "Profile awaiting administrator approval."
    if person.person_type == PersonType.GUEST and person.is_expired():
        expired_at = person.valid_until.strftime("%d %b %Y %H:%M")
        return "expired", f"Guest pass expired {expired_at} UTC."
    return "ok", None


class AccessService:
    def __init__(self, db: Session, faces: FaceService, settings: Settings) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings

    def scan(self, image: bytes, mode: DirectionMode = "auto", capture: bool = False) -> ScanResult:
        """Recognise the face in a frame and record the passage.

        With `capture`, an unrecognised face is saved (once per face; see CaptureService). The
        kiosk asks for that on the scan that leads to its "guest or team member?" screen.
        """
        result = self.faces.identify(image)
        if result.face is None:
            return ScanResult(status="no_face")

        face = FaceBox(box=result.face.box, score=result.face.score, image_size=result.image_size)
        person = self.db.get(Person, result.match.person_id) if result.match else None
        if person is None:
            info = None
            if capture:
                unknown, created = CaptureService(self.db, self.faces, self.settings).capture(
                    result.face
                )
                info = CaptureInfo(
                    token=unknown.token,
                    new=created,
                    sightings=unknown.sightings,
                    samples=unknown.sample_count,
                    first_seen_at=unknown.first_seen_at,
                )
            return ScanResult(status="unknown", face=face, capture=info)

        similarity = result.match.similarity
        access = self._record_passage(person, mode, similarity)
        hours = points = None
        if person.person_type == PersonType.USER:
            hours = Attendance(self.db, self.settings).summary(person)
            points = Points(self.db, self.settings).season_total(person)
        return ScanResult(
            status="recognized",
            face=face,
            person=PersonPublic.model_validate(person),
            similarity=round(similarity, 4),
            access=access,
            hours=hours,
            points=points,
            site=site_status(self.db, self.settings),
        )

    def sign_in_new(self, person: Person) -> AccessResult:
        """Someone who just registered at the kiosk is at the door: sign them in (if allowed)."""
        now = utcnow()
        code, reason = evaluate_access(person)
        granted = code == "ok"
        if granted:
            person.is_inside = True
            person.last_seen_at = now
        self.db.add(
            AccessEvent(
                person_id=person.id,
                person_name=person.full_name,
                person_type=person.person_type,
                direction=Direction.IN,
                granted=granted,
                reason=reason,
                reason_code=None if granted else code,
                source="register",
                created_at=now,
            )
        )
        self.db.commit()
        return AccessResult(
            granted=granted, code=code, direction=Direction.IN, reason=reason, at=now, repeat=False
        )

    def _record_passage(
        self, person: Person, mode: DirectionMode, similarity: float
    ) -> AccessResult:
        now = utcnow()
        direction = self._resolve_direction(person, mode)

        code, reason = evaluate_access(person)
        granted = code == "ok"

        # Someone standing in front of the camera is scanned repeatedly: within the cooldown
        # window, repeat the last decision instead of toggling them in and out. A changed
        # outcome (e.g. reception just approved or disabled them) is always recorded at once.
        last = self._last_event(person.id)
        cooldown = timedelta(seconds=self.settings.scan_cooldown_seconds)
        if last and last.source == "register":
            # Just registered and signed in at the kiosk: don't sign them out if they linger.
            cooldown = max(cooldown, REGISTER_GRACE)
        if (
            last
            and now - last.created_at < cooldown
            and last.granted == granted
            and (mode == "auto" or last.direction == direction)
        ):
            return AccessResult(
                granted=last.granted,
                code=code,
                direction=last.direction,
                reason=last.reason,
                at=last.created_at,
                repeat=True,
            )
        if granted:
            person.is_inside = direction == Direction.IN
            person.last_seen_at = now

        event = AccessEvent(
            person_id=person.id,
            person_name=person.full_name,
            person_type=person.person_type,
            direction=direction,
            granted=granted,
            reason=reason,
            reason_code=None if granted else code,
            similarity=round(similarity, 4),
            created_at=now,
        )
        self.db.add(event)
        self.db.commit()
        return AccessResult(
            granted=granted, code=code, direction=direction, reason=reason, at=now, repeat=False
        )

    @staticmethod
    def _resolve_direction(person: Person, mode: DirectionMode) -> Direction:
        if mode == "auto":
            return Direction.OUT if person.is_inside else Direction.IN
        return Direction(mode)

    def _last_event(self, person_id: int) -> AccessEvent | None:
        return self.db.scalar(
            select(AccessEvent)
            .where(AccessEvent.person_id == person_id)
            .order_by(AccessEvent.created_at.desc(), AccessEvent.id.desc())
            .limit(1)
        )

    # --------------------------------------------------------------- access log
    def list_events(
        self,
        limit: int = 50,
        offset: int = 0,
        person_id: int | None = None,
        direction: Direction | None = None,
        granted: bool | None = None,
        query: str | None = None,
    ) -> tuple[list[AccessEvent], int]:
        conditions = []
        if person_id is not None:
            conditions.append(AccessEvent.person_id == person_id)
        if direction is not None:
            conditions.append(AccessEvent.direction == direction)
        if granted is not None:
            conditions.append(AccessEvent.granted.is_(granted))
        if query:
            conditions.append(AccessEvent.person_name.ilike(f"%{query.strip()}%"))

        total = self.db.scalar(select(func.count(AccessEvent.id)).where(*conditions)) or 0
        items = self.db.scalars(
            select(AccessEvent)
            .where(*conditions)
            .order_by(AccessEvent.created_at.desc(), AccessEvent.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    def clear_events(self) -> int:
        result = self.db.execute(delete(AccessEvent))
        self.db.commit()
        return result.rowcount or 0
