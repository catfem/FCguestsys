"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request, UploadFile
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import FaceService
from app.services.access import AccessService
from app.services.captures import CaptureService
from app.services.errors import AuthenticationError, PayloadTooLargeError
from app.services.people import PeopleService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_faces(request: Request) -> FaceService:
    return request.app.state.faces


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


SettingsDep = Annotated[Settings, Depends(get_settings)]
FacesDep = Annotated[FaceService, Depends(get_faces)]
DbDep = Annotated[Session, Depends(get_db)]


def get_people_service(db: DbDep, faces: FacesDep, settings: SettingsDep) -> PeopleService:
    return PeopleService(db, faces, settings)


def get_access_service(db: DbDep, faces: FacesDep, settings: SettingsDep) -> AccessService:
    return AccessService(db, faces, settings)


def get_capture_service(db: DbDep, faces: FacesDep, settings: SettingsDep) -> CaptureService:
    return CaptureService(db, faces, settings)


PeopleDep = Annotated[PeopleService, Depends(get_people_service)]
AccessDep = Annotated[AccessService, Depends(get_access_service)]
CapturesDep = Annotated[CaptureService, Depends(get_capture_service)]


def require_admin(request: Request) -> str:
    username = request.session.get("admin")
    if not username:
        raise AuthenticationError("Admin login required")
    return username


def read_uploads(files: list[UploadFile], max_bytes: int) -> list[bytes]:
    """Read uploaded files into memory, enforcing a per-file size limit."""
    contents: list[bytes] = []
    for upload in files:
        data = upload.file.read(max_bytes + 1)
        if len(data) > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise PayloadTooLargeError(
                f"'{upload.filename}' exceeds {limit_mb} MB",
                filename=upload.filename,
                limit_mb=limit_mb,
            )
        contents.append(data)
    return contents
