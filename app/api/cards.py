"""Member cards people made on the team website (services.member_cards), for the admin panel:
every card, who wants which physical card and its fee, taking a card down, and the kinds of
physical card the team makes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import AccountDep, AdminDep, DbDep, MentorDep, require_account
from app.models import PhysicalCard
from app.services.member_cards import FEE_MAX, MemberCards, kind_out
from app.services.website import DEFAULT_URL, WebsiteSettings

router = APIRouter(
    prefix="/api/admin/member-cards",
    tags=["member cards"],
    dependencies=[Depends(require_account)],
)


class CardChange(BaseModel):
    hidden: bool | None = None  # admins: take the card down, or put it back


class PhysicalChange(BaseModel):
    state: PhysicalCard | None  # mentors: made, handed over, back to wanted; null cancels it


class KindIn(BaseModel):
    name_en: Annotated[str, Field(min_length=1, max_length=60)]
    name_zh: Annotated[str, Field(max_length=60)] = ""
    fee: Annotated[int, Field(ge=0, le=FEE_MAX)] = 0
    note_en: Annotated[str, Field(max_length=200)] = ""
    note_zh: Annotated[str, Field(max_length=200)] = ""
    active: bool = True


def _changed(request: Request) -> None:
    """The website shows cards from its own copy: send it the change now."""
    link = getattr(request.app.state, "website_link", None)
    if link is not None:
        link.profiles_changed()


@router.get("")
def overview(db: DbDep, _: AccountDep) -> dict:
    out = MemberCards(db).overview()
    row = WebsiteSettings(db).get()
    out["website"] = (row.url if row else DEFAULT_URL).rstrip("/")
    return out


@router.patch("/{person_id}")
def change_card(person_id: int, body: CardChange, request: Request, db: DbDep, _: AdminDep) -> dict:
    if body.hidden is not None:
        MemberCards(db).set_hidden(person_id, body.hidden)
        _changed(request)
    return {"ok": True}


@router.put("/{person_id}/physical")
def change_physical(person_id: int, body: PhysicalChange, db: DbDep, _: MentorDep) -> dict:
    MemberCards(db).set_physical(person_id, body.state)
    return {"ok": True}


@router.get("/{person_id}/photo")
def card_photo(person_id: int, db: DbDep, _: AccountDep) -> Response:
    photo = MemberCards(db).photo(person_id)
    if photo is None:
        return Response(status_code=404)
    return Response(
        photo, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"}
    )


@router.post("/kinds")
def add_kind(body: KindIn, db: DbDep, _: AdminDep) -> dict:
    return kind_out(MemberCards(db).save_kind(None, body.model_dump()))


@router.put("/kinds/{kind_id}")
def change_kind(kind_id: int, body: KindIn, db: DbDep, _: AdminDep) -> dict:
    return kind_out(MemberCards(db).save_kind(kind_id, body.model_dump()))
