"""Messages between students and the mentors.

A student writes from their own phone (linked with a QR code, see services.phone_links) to the
team's mentors as a group: one conversation per student, which any mentor or admin can read and
answer from the admin panel or the app. View-only accounts do not see messages. The app on a
mentor's phone notifies new messages (GET /api/auth/alerts); a student's phone notifies answers.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Account, Message, Person, PersonType, PhoneLink, utcnow
from app.schemas import Conversation, MemberBrief, MessageAlert, MessageOut, Thread
from app.services.errors import InvalidInputError, NotFoundError, RateLimitedError

MAX_LENGTH = 1000
# A student may send this many messages in this long: enough to talk, not to flood the mentors.
BURST = 10
BURST_WINDOW = timedelta(minutes=10)


def _clean(body: str) -> str:
    text = "\n".join(line.rstrip() for line in body.strip().splitlines())
    if not text:
        raise InvalidInputError("Write a message first.", "message_empty")
    if len(text) > MAX_LENGTH:
        raise InvalidInputError(
            f"Messages are at most {MAX_LENGTH} characters.", "message_too_long", max=MAX_LENGTH
        )
    return text


class MessageService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _thread(self, person_id: int) -> list[Message]:
        return list(
            self.db.scalars(
                select(Message).where(Message.person_id == person_id).order_by(Message.id)
            )
        )

    def _mark_read(self, person_id: int, from_student: bool, now: datetime) -> None:
        self.db.execute(
            update(Message)
            .where(
                Message.person_id == person_id,
                Message.from_student.is_(from_student),
                Message.read_at.is_(None),
            )
            .values(read_at=now)
        )
        self.db.commit()

    # ------------------------------------------------------------ the student
    def for_student(self, person: Person, now: datetime | None = None) -> list[Message]:
        """The student's conversation; the mentors' answers count as read now."""
        self._mark_read(person.id, from_student=False, now=now or utcnow())
        return self._thread(person.id)

    def student_sends(self, person: Person, body: str, now: datetime | None = None) -> Message:
        now = now or utcnow()
        text = _clean(body)
        recent = self.db.scalar(
            select(func.count(Message.id)).where(
                Message.person_id == person.id,
                Message.from_student.is_(True),
                Message.created_at > now - BURST_WINDOW,
            )
        )
        if (recent or 0) >= BURST:
            raise RateLimitedError(
                "That is a lot of messages at once. Wait a few minutes.", "too_many_messages"
            )
        message = Message(
            person_id=person.id,
            from_student=True,
            author_name=person.full_name,
            body=text,
            created_at=now,
        )
        self.db.add(message)
        self.db.commit()
        return message

    def student_state(self, person: Person) -> tuple[int, Message | None]:
        """Unread answers, and the newest answer (for the student's phone to notify)."""
        unread = self.db.scalar(
            select(func.count(Message.id)).where(
                Message.person_id == person.id,
                Message.from_student.is_(False),
                Message.read_at.is_(None),
            )
        )
        latest = self.db.scalar(
            select(Message)
            .where(Message.person_id == person.id, Message.from_student.is_(False))
            .order_by(Message.id.desc())
            .limit(1)
        )
        return unread or 0, latest

    # ------------------------------------------------------------ the mentors
    def _student(self, person_id: int) -> Person:
        person = self.db.get(Person, person_id)
        if person is None or person.person_type != PersonType.USER:
            raise NotFoundError("Person not found", "person_not_found")
        return person

    def conversations(self) -> list[Conversation]:
        """Every student who has messages, the newest conversation first."""
        rows = self.db.execute(
            select(
                Message.person_id,
                func.max(Message.id),
                func.count(Message.id),
                func.count(Message.id).filter(
                    Message.from_student.is_(True), Message.read_at.is_(None)
                ),
            ).group_by(Message.person_id)
        ).all()
        conversations = []
        for person_id, last_id, total, unread in rows:
            person = self.db.get(Person, person_id)
            last = self.db.get(Message, last_id)
            if person is None or last is None:
                continue
            conversations.append(
                Conversation(
                    person=MemberBrief.model_validate(person),
                    last=MessageOut.model_validate(last),
                    unread=unread,
                    messages=total,
                )
            )
        conversations.sort(key=lambda c: c.last.id, reverse=True)
        return conversations

    def thread(self, person_id: int, now: datetime | None = None) -> Thread:
        """A student's conversation; their messages count as read by the mentors now."""
        person = self._student(person_id)
        self._mark_read(person.id, from_student=True, now=now or utcnow())
        has_phone = self.db.scalar(
            select(func.count(PhoneLink.id)).where(PhoneLink.person_id == person.id)
        )
        return Thread(
            person=MemberBrief.model_validate(person),
            has_phone=bool(has_phone),
            messages=[MessageOut.model_validate(m) for m in self._thread(person.id)],
        )

    def mentor_sends(
        self, person_id: int, account: Account, body: str, now: datetime | None = None
    ) -> Message:
        person = self._student(person_id)
        now = now or utcnow()
        message = Message(
            person_id=person.id,
            from_student=False,
            account_id=account.id,
            author_name=account.display_name or account.username,
            body=_clean(body),
            created_at=now,
        )
        self.db.add(message)
        # Answering reads the conversation.
        self.db.execute(
            update(Message)
            .where(
                Message.person_id == person.id,
                Message.from_student.is_(True),
                Message.read_at.is_(None),
            )
            .values(read_at=now)
        )
        self.db.commit()
        return message

    def alert(self) -> MessageAlert | None:
        """Students' messages no mentor has read: what the mentors' phones notify."""
        unread = self.db.scalar(
            select(func.count(Message.id)).where(
                Message.from_student.is_(True), Message.read_at.is_(None)
            )
        )
        if not unread:
            return None
        latest = self.db.scalar(
            select(Message)
            .where(Message.from_student.is_(True), Message.read_at.is_(None))
            .order_by(Message.id.desc())
            .limit(1)
        )
        return MessageAlert(
            unread=unread,
            latest_id=latest.id,
            person_id=latest.person_id,
            full_name=latest.author_name,
            body=latest.body[:200],
        )
