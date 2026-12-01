"""Enrolment and management of people and their face samples."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.core import DetectedFace, FaceService
from app.core.imaging import (
    InvalidImageError,
    embedding_from_bytes,
    embedding_to_bytes,
    encode_jpeg,
)
from app.models import AccessEvent, FaceSample, Person, PersonStatus, PersonType, utcnow
from app.schemas import PersonFields, PersonUpdate, Stats
from app.services.errors import ConflictError, InvalidInputError, NotFoundError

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

        return Stats(
            users=count(Person.person_type == PersonType.USER),
            guests=count(Person.person_type == PersonType.GUEST),
            pending=count(Person.status == PersonStatus.PENDING),
            inside=count(Person.is_inside.is_(True)),
            expired_guests=count(Person.person_type == PersonType.GUEST, Person.valid_until < now),
            events_24h=count_events(),
            granted_24h=count_events(AccessEvent.granted.is_(True)),
            denied_24h=count_events(AccessEvent.granted.is_(False)),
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
        detected = self._extract_faces(images)
        self._ensure_not_registered(detected)
        self._ensure_member_id_free(fields.member_id)

        if person_type == PersonType.GUEST and valid_until is None:
            valid_until = utcnow() + timedelta(hours=self.settings.guest_pass_hours)

        person = Person(
            person_type=person_type,
            status=status,
            valid_until=valid_until,
            **fields.model_dump(include=set(PersonFields.model_fields)),
        )
        self.db.add(person)
        self.db.flush()
        if not person.member_id:
            prefix = "G" if person_type == PersonType.GUEST else "U"
            person.member_id = f"{prefix}-{person.id:05d}"

        samples = self._create_samples(person, detected)
        self.db.commit()
        self._index_samples(samples)
        return person, len(samples)

    def add_samples(self, person_id: int, images: Sequence[bytes]) -> list[FaceSample]:
        person = self.get(person_id)
        detected = self._extract_faces(images)
        self._ensure_not_registered(detected, allow_person_id=person.id)
        samples = self._create_samples(person, detected)
        self.db.commit()
        self._index_samples(samples)
        return samples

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
        for key, value in data.items():
            setattr(person, key, value)
        self.db.commit()
        return person

    def delete(self, person_id: int) -> None:
        person = self.get(person_id)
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
            self.db.delete(person)
        self.db.commit()
        for person in expired:
            self.faces.index.remove_person(person.id)
        return len(expired)

    def reload_index(self) -> None:
        rows = self.db.execute(select(FaceSample.id, FaceSample.person_id, FaceSample.embedding))
        self.faces.index.bulk_load(
            (sample_id, person_id, embedding_from_bytes(blob))
            for sample_id, person_id, blob in rows
        )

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

    def _ensure_member_id_free(self, member_id: str | None) -> None:
        if member_id and self.db.scalar(select(Person.id).where(Person.member_id == member_id)):
            raise ConflictError(
                f"ID '{member_id}' is already in use.", "member_id_taken", member_id=member_id
            )

    def _create_samples(self, person: Person, detected: Sequence[DetectedFace]) -> list[FaceSample]:
        samples = [
            FaceSample(
                person=person,
                embedding=embedding_to_bytes(face.embedding),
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
                sample.id, sample.person_id, embedding_from_bytes(sample.embedding)
            )
