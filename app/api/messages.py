"""Students' messages, for mentors and admins (see services.messages)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import DbDep, MentorDep, SettingsDep, require_mentor_role
from app.schemas import Conversation, MessageIn, MessageOut, Thread
from app.services.messages import MessageService

router = APIRouter(
    prefix="/api/admin", tags=["messages"], dependencies=[Depends(require_mentor_role)]
)


@router.get("/messages")
def conversations(db: DbDep, settings: SettingsDep) -> list[Conversation]:
    """Every student who has written or been written to, the newest conversation first."""
    return MessageService(db, settings).conversations()


@router.get("/people/{person_id}/messages")
def thread(person_id: int, db: DbDep, settings: SettingsDep) -> Thread:
    """A student's conversation, oldest first. Opening it marks their messages read."""
    return MessageService(db, settings).thread(person_id)


@router.post("/people/{person_id}/messages", status_code=201)
def answer(
    person_id: int, body: MessageIn, account: MentorDep, db: DbDep, settings: SettingsDep
) -> MessageOut:
    """Write to a student; their phone shows it (and notifies them)."""
    message = MessageService(db, settings).mentor_sends(person_id, account, body.body)
    return MessageOut.model_validate(message)
