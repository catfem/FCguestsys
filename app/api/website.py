"""The link to the team website (services.website_link), for admins: its address, its key and
whether it is connected. What the website may ask through it is in services.website."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Request

from app.api.deps import AdminDep, DbDep
from app.schemas import WebsiteLinkIn, WebsiteLinkOut, WebsiteLinkStatus
from app.services.website import DEFAULT_URL, WebsiteSettings

router = APIRouter(prefix="/api/admin/website", tags=["website"])


def _out(request: Request, db) -> WebsiteLinkOut:
    row = WebsiteSettings(db).get()
    status = asdict(request.app.state.website_link.status)
    return WebsiteLinkOut(
        url=row.url if row else DEFAULT_URL,
        enabled=bool(row and row.enabled),
        key=row.key if row else None,
        default_url=DEFAULT_URL,
        status=WebsiteLinkStatus(**status),
    )


@router.get("")
def get_link(request: Request, db: DbDep, _: AdminDep) -> WebsiteLinkOut:
    return _out(request, db)


@router.put("")
def save_link(body: WebsiteLinkIn, request: Request, db: DbDep, _: AdminDep) -> WebsiteLinkOut:
    """Turn the link on or off, or point it at another address. The first time makes the key."""
    WebsiteSettings(db).save(body.url, body.enabled)
    request.app.state.website_link.wake()
    return _out(request, db)


@router.post("/key")
def new_key(request: Request, db: DbDep, _: AdminDep) -> WebsiteLinkOut:
    """A new key: the old one stops working at once, so the website needs the new one too."""
    WebsiteSettings(db).new_key()
    request.app.state.website_link.wake()
    return _out(request, db)
