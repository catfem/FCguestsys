"""Enrolment and management of people and their face samples."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload, undefer_group

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import InvalidImageError, encode_jpeg
from app.models import (
    AccessEvent,
    AccessPhoto,
    Account,
    AccountRole,
    Direction,
    FaceSample,
    Person,
    PersonStatus,
    PersonType,
    Role,
    UnknownFace,
    utcnow,
)
from app.schemas import PersonFields, PersonUpdate, Stats
from app.services.attendance import NIGHT_ENDS, NIGHT_STARTS, Attendance
from app.services.errors import ConflictError, InvalidInputError, NotFoundError
from app.services.learning import SOURCE as LEARNED
from app.services.team import member_only, resolve_role, site_status

logger = logging.getLogger(__name__)

MAX_IMAGES_PER_REQUEST = 20


class PeopleService:
    def __init__(self, db: Session, faces: FaceService, settings: Settings) -> None:
        self.db = db
        self.faces = faces
        self.settings = settings

    # ------------------------------------------------------------------ queries
    def get(self, person_id: int) -> Person:
        person = self.db.get(Person, person_id, options=[selectinload(Person.samples)])
        if person is None:
            raise NotFoundError("Person not found", "person_not_found")
        return person

    def list(
        self,
        query: str | None = None,
        person_type: PersonType | None = None,
        status: PersonStatus | None = None,
        inside: bool | None = None,
    ) -> Sequence[Person]:
        stmt = select(Person).options(selectinload(Person.samples)).order_by(Person.full_name)
        if query:
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Person.full_name.ilike(pattern),
                    Person.member_id.ilike(pattern),
                    Person.job_title.ilike(pattern),
                    Person.department.ilike(pattern),
                )
            )
        if person_type:
            stmt = stmt.where(Person.person_type == person_type)
        if status:
            stmt = stmt.where(Person.status == status)
        if inside is not None:
            stmt = stmt.where(Person.is_inside == inside)
        return self.db.scalars(stmt).all()

    def stats(self) -> Stats:
        now = utcnow()
        since = now - timedelta(hours=24)

        def count(*conditions) -> int:
            return self.db.scalar(select(func.count(Person.id)).where(*conditions)) or 0

        def count_events(*conditions) -> int:
            stmt = select(func.count(AccessEvent.id)).where(AccessEvent.created_at >= since)
            return self.db.scalar(stmt.where(*conditions)) or 0

        member = Person.person_type == PersonType.USER
        return Stats(
            users=count(member),
            students=count(member, or_(Person.role == Role.STUDENT, Person.role.is_(None))),
            mentors=count(member, Person.role == Role.MENTOR),
            guests=count(Person.person_type == PersonType.GUEST),
            pending=count(Person.status == PersonStatus.PENDING),
            inside=count(Person.is_inside.is_(True)),
            expired_guests=count(Person.person_type == PersonType.GUEST, Person.valid_until < now),
            events_24h=count_events(),
            granted_24h=count_events(AccessEvent.granted.is_(True)),
            denied_24h=count_events(AccessEvent.granted.is_(False)),
            site=site_status(self.db, self.settings, now),
            team_hours_week=Attendance(self.db, self.settings).team_week_total(now),
            late_night_names=self._late_night_names(now),
            unregistered_today=self.db.scalar(
                select(func.count(UnknownFace.id)).where(
                    UnknownFace.last_seen_at >= self._local_midnight(now)
                )
            )
            or 0,
        )

    def _local_midnight(self, now: datetime) -> datetime:
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        midnight = datetime.combine(local.date(), time(0), tzinfo=self.settings.tz)
        return midnight.astimezone(UTC).replace(tzinfo=None)

    def _late_night_names(self, now: datetime) -> list[str]:
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz).time()
        if not NIGHT_STARTS <= local < NIGHT_ENDS:  # same window as services.presence
            return []
        return list(
            self.db.scalars(
                select(Person.full_name)
                .where(Person.is_inside.is_(True))
                .order_by(Person.full_name)
            )
        )

    # ---------------------------------------------------------------- enrolment
    def enroll(
        self,
        fields: PersonFields,
        person_type: PersonType,
        images: Sequence[bytes],
        status: PersonStatus = PersonStatus.ACTIVE,
        valid_until: datetime | None = None,
    ) -> tuple[Person, int]:
        """Create a person from profile fields plus one or more face images."""
        return self.enroll_detected(
            fields,
            person_type,
            self._extract_faces(images),
            status=status,
            valid_until=valid_until,
        )

    def enroll_detected(
        self,
        fields: PersonFields,
        person_type: PersonType,
        detected: Sequence[DetectedFace],
        status: PersonStatus = PersonStatus.ACTIVE,
        valid_until: datetime | None = None,
    ) -> tuple[Person, int]:
        """Create a person from faces already found (e.g. a face saved at the kiosk)."""
        role = resolve_role(person_type, fields.role)
        subteam = member_only(person_type, fields.subteam)
        self._ensure_not_registered(detected)
        self._ensure_member_id_free(fields.member_id)

        if person_type == PersonType.GUEST and valid_until is None:
            valid_until = utcnow() + timedelta(hours=self.settings.guest_pass_hours)

        profile = fields.model_dump(include=set(PersonFields.model_fields) - {"role", "subteam"})
        person = Person(
            person_type=person_type,
            status=status,
            valid_until=valid_until,
            role=role,
            subteam=subteam,
            **profile,
        )
        self.db.add(person)
        self.db.flush()
        if not person.member_id:
            person.member_id = self._next_member_id(person)

        samples = self._create_samples(person, detected)
        self.db.commit()
        self._index_samples(samples)
        self.prune_learned()
        return person, len(samples)

    def add_samples(
        self, person_id: int, images: Sequence[bytes], anyway: bool = False
    ) -> list[FaceSample]:
        """More photos of someone. A photo that looks more like someone else on file is refused
        (`face_registered`) unless `anyway`: a mentor has seen the warning and says it is this
        person. That is exactly the case of someone the kiosk keeps calling by another name (their
        own photos too few or too unlike them), and their new photos are what fixes it."""
        person = self.get(person_id)
        detected = self._extract_faces(images)
        if not anyway:
            self._ensure_not_registered(detected, allow_person_id=person.id)
        samples = self._create_samples(person, detected)
        self.db.commit()
        self._index_samples(samples)
        self.prune_learned()
        return samples

    def add_detected(
        self, person: Person, detected: Sequence[DetectedFace], anyway: bool = False
    ) -> list[FaceSample]:
        """Add faces already found (e.g. a face saved at the kiosk) as samples of `person`
        (`anyway`: as in add_samples)."""
        if not anyway:
            self._ensure_not_registered(detected, allow_person_id=person.id)
        samples = self._create_samples(person, detected)
        self.db.flush()
        return samples

    def index_samples(self, samples: Sequence[FaceSample]) -> None:
        """Make samples recognisable; call after the commit that saved them."""
        self._index_samples(samples)
        self.prune_learned()

    def prune_learned(self) -> int:
        """Remove photos the kiosk learned that look more like someone else's registered photos
        than their own person's (FaceIndex.misplaced_learned): the kiosk once took that face for
        theirs, and kept it, so it went on calling them by the other name. Runs at start-up and
        whenever photos are added: someone's new photos can show that a photo learned for
        another person was really them. Returns how many were removed."""
        misplaced = self.faces.index.misplaced_learned(
            self.faces.match_threshold, self.faces.match_gap
        )
        removed = []
        for item in misplaced:
            sample = self.db.get(FaceSample, item.sample_id)
            if sample is not None and sample.source == LEARNED:
                self.db.delete(sample)
                removed.append(item)
        if not removed:
            return 0
        self.db.commit()
        for item in removed:
            self.faces.index.remove_sample(item.sample_id)
            logger.warning(
                "Removed kiosk photo %d of person %d: it looks like person %d's photos "
                "(%.2f, against %.2f for their own)",
                item.sample_id,
                item.person_id,
                item.like_person_id,
                item.similarity,
                item.own_similarity,
            )
        return len(removed)

    def get_sample(self, sample_id: int) -> FaceSample:
        sample = self.db.get(FaceSample, sample_id)
        if sample is None:
            raise NotFoundError("Face sample not found", "sample_not_found")
        return sample

    def delete_sample(self, sample_id: int) -> None:
        sample = self.get_sample(sample_id)
        self.db.delete(sample)
        self.db.commit()
        self.faces.index.remove_sample(sample_id)

    # ------------------------------------------------------------- maintenance
    def update(self, person_id: int, changes: PersonUpdate) -> Person:
        person = self.get(person_id)
        data = changes.model_dump(exclude_unset=True)
        if "member_id" in data and data["member_id"] != person.member_id:
            self._ensure_member_id_free(data["member_id"])
        if data.get("card_id") and data["card_id"] != person.card_id:
            self._ensure_card_id_free(data["card_id"])
        if "card_id" in data and data["card_id"] != person.card_id:
            person.card_status = None  # a new card: they choose again whether it shows status

        person_type = data.get("person_type", person.person_type)
        if "role" in data or "person_type" in data:
            role = data.get("role", person.role)
            if "role" not in data and role is not None:
                # Type changed without a role: keep the role only if it still fits.
                try:
                    role = resolve_role(person_type, role)
                except InvalidInputError:
                    role = None
            data["role"] = resolve_role(person_type, role)
        data["subteam"] = member_only(person_type, data.get("subteam", person.subteam))

        presence = data.pop("is_inside", None)
        for key, value in data.items():
            setattr(person, key, value)
        if presence is not None and presence != person.is_inside:
            self._record_manual_presence(person, presence)
        self.db.commit()
        return person

    def _record_manual_presence(self, person: Person, inside: bool) -> None:
        """An admin marking someone in or out is logged like a scan, so hours stay right."""
        now = utcnow()
        person.is_inside = inside
        if inside:
            person.last_seen_at = now
        self.db.add(
            AccessEvent(
                person_id=person.id,
                person_name=person.full_name,
                person_type=person.person_type,
                direction=Direction.IN if inside else Direction.OUT,
                granted=True,
                source="admin",
                created_at=now,
            )
        )

    def delete(self, person_id: int) -> None:
        person = self.get(person_id)
        forget_photos_of(self.db, person.id)
        # Their own login goes with them (a mentor's account linked to them only loses the link).
        self.db.execute(
            delete(Account).where(
                Account.person_id == person.id, Account.role == AccountRole.STUDENT
            )
        )
        self.db.delete(person)
        self.db.commit()
        self.faces.index.remove_person(person_id)

    def purge_expired_guests(self) -> int:
        expired = self.db.scalars(
            select(Person).where(
                Person.person_type == PersonType.GUEST, Person.valid_until < utcnow()
            )
        ).all()
        for person in expired:
            forget_photos_of(self.db, person.id)
            self.db.delete(person)
        self.db.commit()
        for person in expired:
            self.faces.index.remove_person(person.id)
        return len(expired)

    def reload_index(self) -> None:
        # Every face's embeddings in one query; photos load only for faces saved before a
        # recognition model was turned on.
        samples = list(self.db.scalars(select(FaceSample).options(undefer_group("vectors"))))
        vectors = self.faces.sample_vectors(samples)
        self.db.commit()  # keeps the embeddings just computed for them, if any
        self.faces.index.bulk_load(
            (sample.id, sample.person_id, vector, sample.source == LEARNED)
            for sample, vector in zip(samples, vectors, strict=True)
        )
        self.prune_learned()

    # ----------------------------------------------------------------- helpers
    def _extract_faces(self, images: Sequence[bytes]) -> list[DetectedFace]:
        if not images:
            raise InvalidInputError("At least one face image is required.", "images_required")
        if len(images) > MAX_IMAGES_PER_REQUEST:
            raise InvalidInputError(
                f"At most {MAX_IMAGES_PER_REQUEST} images per request.",
                "too_many_images",
                max=MAX_IMAGES_PER_REQUEST,
            )

        detected: list[DetectedFace] = []
        for data in images:
            try:
                image = self.faces.load_image(data)
            except InvalidImageError:
                continue
            if face := self.faces.primary_face(image):
                detected.append(face)

        if not detected:
            raise InvalidInputError(
                "No clear face was found. Face the camera in good light and try again.",
                "no_face",
            )
        return detected

    def _ensure_not_registered(
        self, detected: Sequence[DetectedFace], allow_person_id: int | None = None
    ) -> None:
        for face in detected:
            match = self.faces.index.search(face.embedding, self.faces.match_threshold)
            if match and match.person_id != allow_person_id:
                owner = self.db.get(Person, match.person_id)
                name = owner.full_name if owner else "another person"
                raise ConflictError(
                    f"This face is already registered as {name}.", "face_registered", name=name
                )

    def _next_member_id(self, person: Person) -> str:
        """Team numbering: 8806-S07 for students, 8806-M03 for mentors, G-00042 for guests.

        Called after the person's INSERT is flushed, so with SQLite the write lock is already held
        and two kiosks registering at once cannot pick the same number.
        """
        if person.person_type == PersonType.GUEST:
            return f"G-{person.id:05d}"
        letter = "M" if person.role == Role.MENTOR else "S"
        prefix = f"{self.settings.team_number}-{letter}"
        taken = self.db.scalars(
            select(Person.member_id).where(Person.member_id.startswith(prefix, autoescape=True))
        )
        numbers = [int(m[len(prefix) :]) for m in taken if m and m[len(prefix) :].isdigit()]
        return f"{prefix}{max(numbers, default=0) + 1:02d}"

    def _ensure_card_id_free(self, card_id: str) -> None:
        if self.db.scalar(select(Person.id).where(Person.card_id == card_id)):
            raise ConflictError(
                f"The member card {card_id} is someone else's.", "card_id_taken", card_id=card_id
            )

    def _ensure_member_id_free(self, member_id: str | None) -> None:
        if member_id and self.db.scalar(select(Person.id).where(Person.member_id == member_id)):
            raise ConflictError(
                f"ID '{member_id}' is already in use.", "member_id_taken", member_id=member_id
            )

    def _create_samples(self, person: Person, detected: Sequence[DetectedFace]) -> list[FaceSample]:
        samples = [
            FaceSample(
                person=person,
                **self.faces.columns(face.embedding),
                thumbnail=encode_jpeg(face.thumbnail),
                detection_score=face.score,
            )
            for face in detected
        ]
        self.db.add_all(samples)
        self.db.flush()
        return samples

    def _index_samples(self, samples: Sequence[FaceSample]) -> None:
        for sample in samples:
            self.faces.index.add(
                sample.id,
                sample.person_id,
                self.faces.sample_vector(sample),
                learned=sample.source == LEARNED,
            )


def forget_photos_of(db: Session, person_id: int) -> None:
    """Delete the faces kept with a person's access events (they are being deleted)."""
    events = select(AccessEvent.id).where(AccessEvent.person_id == person_id)
    db.execute(delete(AccessPhoto).where(AccessPhoto.event_id.in_(events)))
