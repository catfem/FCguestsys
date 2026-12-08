"""Recognition-driven access decisions and the access log."""

from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import encode_jpeg
from app.core.index import Match
from app.models import (
    AccessEvent,
    AccessPhoto,
    Direction,
    Person,
    PersonStatus,
    PersonType,
    utcnow,
)
from app.schemas import (
    AccessCode,
    AccessResult,
    CaptureInfo,
    FaceBox,
    PersonPublic,
    ScanFace,
    ScanResult,
)
from app.services.attendance import Attendance
from app.services.captures import CaptureService
from app.services.learning import KioskLearning, LearningMemory
from app.services.ledger import Points
from app.services.team import site_status

logger = logging.getLogger(__name__)

DirectionMode = Literal["auto", "in", "out"]
REGISTER_GRACE = timedelta(seconds=90)
# However short the cooldown, someone must be out of the camera's sight this long before the
# kiosk records them again; otherwise a person waiting in front of it would flip in and out.
MIN_AWAY = timedelta(seconds=5)
# A kiosk with several cameras names each one ("Front door"); the name goes in the access log.
CAMERA_NAME_MAX = 40


class Sightings:
    """When a kiosk camera last saw each person (in memory, shared by every kiosk).

    The kiosk scans everyone in view about once a second. While a person stays in view, each
    scan only repeats the decision made when they arrived; they count as arriving again once
    they have been out of sight for the cooldown.

    It also counts the scans that named someone who is not in view yet: their arrival is recorded
    only once FC_KIOSK_CONFIRM_SCANS scans within CONFIRM_WINDOW agree (`agree`).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen: dict[int, datetime] = {}
        self._pending: dict[int, tuple[datetime, int]] = {}  # first scan, scans so far

    def see(self, person_id: int, now: datetime) -> datetime | None:
        """Record a sighting; return the one before it, if any."""
        with self._lock:
            previous = self._seen.get(person_id)
            self._seen[person_id] = now
            return previous

    def last(self, person_id: int) -> datetime | None:
        with self._lock:
            return self._seen.get(person_id)

    def agree(self, person_id: int, now: datetime, needed: int) -> bool:
        """Count a scan that named this person; whether `needed` scans within CONFIRM_WINDOW
        of the first have. One frame can be wrong (a turned head, a shadow, a look-alike); the
        same wrong name from separate frames in a row is far rarer."""
        if needed <= 1:
            return True
        with self._lock:
            first, count = self._pending.get(person_id, (now, 0))
            if now - first > CONFIRM_WINDOW:
                first, count = now, 0
            count += 1
            if count >= needed:
                self._pending.pop(person_id, None)
                return True
            self._pending[person_id] = (first, count)
            if len(self._pending) > 1000:  # names that never got their second scan
                for stale in [
                    pid for pid, (at, _) in self._pending.items() if now - at > CONFIRM_WINDOW
                ]:
                    del self._pending[stale]
            return False

    def forget(self, person_id: int) -> None:
        """An admin said a sighting was someone else: the next scan of them starts afresh."""
        with self._lock:
            self._seen.pop(person_id, None)
            self._pending.pop(person_id, None)


# The scans that must agree on a name (FC_KIOSK_CONFIRM_SCANS) all fall within this time.
CONFIRM_WINDOW = timedelta(seconds=3)


class LivenessMemory:
    """Each person's last few anti-spoofing scores (in memory, shared by every kiosk).

    One frame can mislead in either direction: a real face caught in a dark or blurred frame,
    a phone held at a lucky angle. A person counts as a real face by the average of their last
    LIVENESS_SCANS scans within LIVENESS_WINDOW.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._scores: dict[int, deque[tuple[datetime, float]]] = {}

    def add(self, person_id: int, score: float, now: datetime) -> tuple[float, int]:
        """Record a score; return the average of the recent ones and how many there are."""
        with self._lock:
            recent = self._scores.setdefault(person_id, deque(maxlen=LIVENESS_SCANS))
            while recent and now - recent[0][0] > LIVENESS_WINDOW:
                recent.popleft()
            recent.append((now, score))
            return sum(s for _, s in recent) / len(recent), len(recent)


# A person's anti-spoofing scores from this many scans, this recent, are averaged.
LIVENESS_SCANS = 3
LIVENESS_WINDOW = timedelta(seconds=10)
# A photo is logged as a refusal once this many scans in a row say so; one dark frame of a
# real person (named a moment later) is not worth a line in the access log.
LIVENESS_FIRM = 2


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
    def __init__(
        self,
        db: Session,
        faces: FaceService,
        settings: Settings,
        sightings: Sightings | None = None,
        learning: LearningMemory | None = None,
        liveness: LivenessMemory | None = None,
    ) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings
        self.sightings = sightings or Sightings()
        self.liveness = liveness or LivenessMemory()
        self.learning = KioskLearning(db, faces, settings, learning or LearningMemory())

    def scan(
        self,
        image: bytes,
        mode: DirectionMode = "auto",
        capture: bool = False,
        camera: str | None = None,
    ) -> ScanResult:
        """Recognise every face in a frame and record each person's passage.

        With `capture`, every clear unrecognised face in the frame is saved (once per face; see
        CaptureService). The kiosk asks for that once a stranger has stayed in view, on the scans
        that bring up "guest or team member?" for them; saving each stranger in a group lets
        them register one after another from their own photo. A face turned away or blurred is
        not saved: it would make a poor photo to register from, or to teach the kiosk with.

        A face that looks like a photo or a screen held up to the camera (FC_LIVENESS_MODELS) is
        not named, signed in, saved or learned from; a registered person's is logged as refused.
        Nor is a face that matched two people almost equally ("unsure", FC_MATCH_GAP): a guess
        would sign the wrong person in, and learning from it would make the mistake stick.
        Someone not in view yet is recorded once FC_KIOSK_CONFIRM_SCANS scans agree on them;
        until then the face is "checking" (Sightings.agree).

        `camera` names which of the kiosk's cameras took the frame; it is kept in the access log.
        """
        found = self.faces.identify_all(image, self.settings.kiosk_max_faces)
        if not found:
            return ScanResult(status="no_face")

        faces = []
        for seen in found:
            face, match = seen.face, seen.match
            box = FaceBox(box=face.box, score=face.score, image_size=seen.image_size)
            person = self.db.get(Person, match.person_id) if match else None
            liveness = None if seen.liveness is None else round(seen.liveness, 3)
            if person is None:
                if not self.faces.is_live(seen.liveness):
                    faces.append(
                        ScanFace(status="spoof", face=box, clear=face.clear, liveness=liveness)
                    )
                    continue
                if seen.unsure:
                    faces.append(
                        ScanFace(status="unsure", face=box, clear=face.clear, liveness=liveness)
                    )
                    continue
                info = self._capture(face, camera) if capture and face.clear else None
                faces.append(
                    ScanFace(
                        status="unknown",
                        face=box,
                        capture=info,
                        clear=face.clear,
                        liveness=liveness,
                    )
                )
            elif not self._live_person(person, seen.liveness, match, mode, camera, face):
                faces.append(
                    ScanFace(status="spoof", face=box, clear=face.clear, liveness=liveness)
                )
            elif not self._agreed(person):
                faces.append(
                    ScanFace(status="checking", face=box, clear=face.clear, liveness=liveness)
                )
            else:
                result, event = self._recognized(person, box, match, mode, face, camera)
                result.liveness = liveness
                faces.append(result)
                if result.access.granted:
                    self._learn(person, face, match.similarity, event)

        site = site_status(self.db, self.settings) if any(f.person for f in faces) else None
        first = faces[0]
        return ScanResult(
            status=first.status,
            face=first.face,
            person=first.person,
            similarity=first.similarity,
            access=first.access,
            hours=first.hours,
            points=first.points,
            site=site,
            capture=first.capture,
            faces=faces,
        )

    def _live_person(
        self,
        person: Person,
        score: float | None,
        match: Match,
        mode: DirectionMode,
        camera: str | None,
        face: DetectedFace,
    ) -> bool:
        """Whether a registered person's face is a real one, by their last few scans (see
        LivenessMemory). Once LIVENESS_FIRM scans in a row say it is a photo, that is logged."""
        if score is None:
            return True
        average, scans = self.liveness.add(person.id, score, utcnow())
        if self.faces.is_live(average):
            return True
        if scans >= LIVENESS_FIRM:
            reason = f"Looked like a photo or a screen, not a face (liveness {average:.2f})."
            self._record_passage(
                person,
                mode,
                match.similarity,
                camera,
                refusal=("spoof", reason),
                face=face,
                match=match,
            )
        return False

    def _agreed(self, person: Person) -> bool:
        """Whether enough scans named this person to record them (FC_KIOSK_CONFIRM_SCANS).
        Someone still in view was confirmed when they arrived: their scans only repeat that."""
        now = utcnow()
        last = self.sightings.last(person.id)
        cooldown = timedelta(seconds=self.settings.scan_cooldown_seconds)
        if last is not None and now - last < max(cooldown, MIN_AWAY):
            return True
        return self.sightings.agree(person.id, now, self.settings.kiosk_confirm_scans)

    def _recognized(
        self,
        person: Person,
        box: FaceBox,
        match: Match,
        mode: DirectionMode,
        face: DetectedFace,
        camera: str | None,
    ) -> tuple[ScanFace, AccessEvent | None]:
        access, event = self._record_passage(
            person, mode, match.similarity, camera, face=face, match=match
        )
        hours = points = None
        if person.person_type == PersonType.USER:
            hours = Attendance(self.db, self.settings).summary(person)
            points = Points(self.db, self.settings).season_total(person)
        result = ScanFace(
            status="recognized",
            face=box,
            person=PersonPublic.model_validate(person),
            similarity=round(match.similarity, 4),
            access=access,
            hours=hours,
            points=points,
            clear=face.clear,
        )
        return result, event

    def _learn(
        self, person: Person, face: DetectedFace, similarity: float, event: AccessEvent | None
    ) -> None:
        """Keep a confident kiosk frame as an extra sample (services/learning.py). Learning is
        a bonus: whatever goes wrong with it, the scan still answers."""
        try:
            self.learning.learn(person, face, similarity, event_id=event.id if event else None)
        except Exception:
            self.db.rollback()
            logger.exception("Could not learn a sample for person %s", person.id)

    def _capture(self, face: DetectedFace, camera: str | None) -> CaptureInfo:
        captures = CaptureService(self.db, self.faces, self.settings)
        unknown, created = captures.capture(face, camera=camera)
        return CaptureInfo(
            token=unknown.token,
            new=created,
            sightings=unknown.sightings,
            samples=unknown.sample_count,
            first_seen_at=unknown.first_seen_at,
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
        self,
        person: Person,
        mode: DirectionMode,
        similarity: float,
        camera: str | None = None,
        refusal: tuple[AccessCode, str] | None = None,
        face: DetectedFace | None = None,
        match: Match | None = None,
    ) -> tuple[AccessResult, AccessEvent | None]:
        """Sign `person` in or out (or log why not). `refusal`: refused for this code and
        reason whatever their profile says (a photo held up to the camera). `face` and `match`:
        the face the kiosk saw, kept with a new event as its photo (FC_ACCESS_PHOTO_DAYS), and
        who came second. Returns the result and the event behind it (the earlier one when the
        decision only repeats), if any."""
        now = utcnow()
        direction = self._resolve_direction(person, mode)

        code, reason = refusal or evaluate_access(person)
        granted = code == "ok"

        # Someone in front of the camera is scanned about once a second: while they stay in
        # view, and within the cooldown after their last passage, repeat the last decision
        # instead of toggling them in and out. A changed outcome (e.g. a mentor just approved
        # or disabled them) is always recorded at once.
        last = self._last_event(person.id)
        cooldown = timedelta(seconds=self.settings.scan_cooldown_seconds)
        previous_sighting = self.sightings.see(person.id, now)
        in_view = previous_sighting is not None and now - previous_sighting < max(
            cooldown, MIN_AWAY
        )
        if last and last.source == "register":
            # Just registered and signed in at the kiosk: don't sign them out if they linger.
            cooldown = max(cooldown, REGISTER_GRACE)
        # An entry camera and an exit camera that both see someone (say, standing between them)
        # would sign them in and out on every scan. While they stay in view, a camera other than
        # the one that recorded their last passage only repeats it. One camera switched from
        # entry to exit still records the other way at once.
        other_camera = last is not None and last.camera != camera
        if (
            last
            and (in_view or now - last.created_at < cooldown)
            and last.granted == granted
            and (granted or last.reason_code == code)
            and (mode == "auto" or last.direction == direction or (in_view and other_camera))
        ):
            repeated = AccessResult(
                granted=last.granted,
                code=code,
                direction=last.direction,
                reason=last.reason,
                at=last.created_at,
                repeat=True,
            )
            return repeated, last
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
            camera=camera,
            created_at=now,
        )
        if match is not None and match.runner_up_id is not None:
            second = self.db.get(Person, match.runner_up_id)
            event.runner_up_id = match.runner_up_id
            event.runner_up_name = second.full_name if second else None
            event.runner_up_similarity = round(match.runner_up, 4)
        self.db.add(event)
        if face is not None and self.settings.access_photo_days > 0:
            self.db.flush()
            self.db.add(
                AccessPhoto(
                    event_id=event.id,
                    **self.faces.columns(face.embedding),
                    thumbnail=encode_jpeg(face.thumbnail),
                    detection_score=face.score,
                    created_at=now,
                )
            )
        self.db.commit()
        result = AccessResult(
            granted=granted, code=code, direction=direction, reason=reason, at=now, repeat=False
        )
        return result, event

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
        close: bool = False,
    ) -> tuple[list[AccessEvent], int]:
        """`close`: only close calls and names marked wrong (services/corrections.py)."""
        from app.services.corrections import close_call_condition

        conditions = []
        if close:
            conditions.append(close_call_condition())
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
        self.db.execute(delete(AccessPhoto))
        result = self.db.execute(delete(AccessEvent))
        self.db.commit()
        return result.rowcount or 0
