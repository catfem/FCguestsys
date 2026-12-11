"""Application factory and entry point."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import cv2
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__
from app.api import admin, auth, cards, kiosk, messages, phones, schedule, student, website
from app.config import PROJECT_ROOT, Settings, get_settings
from app.core import FaceEngine, FaceService, OpenCVFaceEngine
from app.core.imaging import InvalidImageError
from app.core.liveness import load_checker
from app.core.recognizers import MODELS, SFACE
from app.core.service import LivenessScorer
from app.database import create_db_engine, create_session_factory, upgrade_schema
from app.security import LoginThrottle, on_local_network, through_quick_tunnel
from app.services.access import LivenessMemory, Sightings
from app.services.accounts import AccountService
from app.services.attendance import Attendance
from app.services.backup import Backups
from app.services.captures import CaptureService
from app.services.corrections import purge_photos
from app.services.errors import ServiceError
from app.services.export import DataExport
from app.services.learning import LearningMemory
from app.services.people import PeopleService
from app.services.presence import Presence
from app.services.qr_signin import QrSignIns
from app.services.updates import Updates
from app.services.website_link import WebsiteLink

logger = logging.getLogger("fcguestsys")

WEB_DIR = PROJECT_ROOT / "web"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'"
    ),
}
# The public address always has a real certificate (Cloudflare's): browsers keep to HTTPS there.
# Not on the workshop network, where --https uses a self-signed one a browser must be able to skip.
HSTS = "max-age=31536000"
API_DOCS = ("/docs", "/redoc", "/openapi.json")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
QUICK_TUNNEL_OFF = (
    "Quick tunnels (temporary trycloudflare.com addresses) are turned off on this server. Use its "
    "own address. Whoever runs the server can turn them on for a demonstration with "
    "FC_ALLOW_QUICK_TUNNEL=true in .env."
)
# A browser opening a page at the quick address: no scripts or styles (they would be refused too).
QUICK_TUNNEL_OFF_PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quick tunnels are off</title></head>
<body>
<h1>Quick tunnels are off</h1>
<p>{QUICK_TUNNEL_OFF}</p>
<h1 lang="zh-Hant">快速通道已關閉</h1>
<p lang="zh-Hant">這台伺服器不接受快速通道（trycloudflare.com 的臨時位址）。\
請使用伺服器自己的位址。\
管理伺服器的人可以在 .env 設定 FC_ALLOW_QUICK_TUNNEL=true，暫時開啟它來展示。</p>
</body></html>
"""


def cross_site(request: Request, settings: Settings) -> bool:
    """A change (POST, PUT, PATCH, DELETE) that a page on another website made the browser send.

    The admin cookie is SameSite=strict, but a sibling subdomain (8806web.example.org next to
    8806.example.org) is the "same site", so its pages could still post forms here with it, such
    as a backup to restore. Browsers say where a request comes from (Sec-Fetch-Site, else
    Origin); the Android app and scripts send neither, and carry no one else's cookies.
    """
    if request.method not in UNSAFE_METHODS:
        return False
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None:
        return fetch_site not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if origin is None:
        return False
    ours = {request.headers.get("host", ""), request.headers.get("x-forwarded-host", "")}
    if settings.public_url:
        ours.add(urlsplit(settings.public_url).netloc)
    return urlsplit(origin).netloc.lower() not in {host.lower() for host in ours if host}


def build_engine(settings: Settings) -> OpenCVFaceEngine:
    """YuNet + SFace, and the other recognition models FC_FACE_MODELS weighs. One whose file is
    missing or will not load is left out with a warning: faces are recognised without it."""
    extras = []
    for name, weight in settings.face_model_weights().items():
        model = MODELS[name]
        if model is SFACE or weight <= 0:
            continue
        path = settings.models_dir / model.file
        if path.is_file():
            extras.append((model, path))
        else:
            logger.warning(
                "%s (%s) is not in %s, so faces are recognised without it. "
                "Run: python scripts/download_models.py",
                model.title,
                model.file,
                settings.models_dir,
            )

    def engine(extra_models: list) -> OpenCVFaceEngine:
        return OpenCVFaceEngine(
            settings.detector_path,
            settings.recognizer_path,
            score_threshold=settings.detection_score_threshold,
            extra_models=extra_models,
        )

    try:
        return engine(extras)
    except cv2.error as exc:
        if not extras:
            raise
        names = ", ".join(model.file for model, _ in extras)
        logger.warning("Could not load %s (%s); recognising faces with SFace only", names, exc)
        return engine([])


def build_liveness(settings: Settings) -> LivenessScorer | None:
    """The anti-spoofing models FC_LIVENESS_MODELS weighs. One whose file is missing or will not
    load is left out with a warning; with none left, photos are not told from faces."""
    weights = settings.liveness_weights()
    if not weights:
        logger.info("Anti-spoofing is off (FC_LIVENESS_MODELS=off)")
        return None
    try:
        checker, missing = load_checker(settings.models_dir, weights)
    except cv2.error as exc:
        logger.warning("Could not load the anti-spoofing models (%s): photos are not refused", exc)
        return None
    for path in missing:
        logger.warning(
            "%s is missing, so the kiosk %s. Run: python scripts/download_models.py",
            path,
            "does without it" if checker else "cannot tell photos and screens from faces",
        )
    return checker


def create_app(
    settings: Settings | None = None,
    engine: FaceEngine | None = None,
    liveness: LivenessScorer | None = None,
) -> FastAPI:
    """Build the FastAPI app. ``engine`` can be injected (e.g. a fake in tests), and with it
    ``liveness`` (anti-spoofing; none unless given)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db_engine = create_db_engine(settings.database_url)
        for column in upgrade_schema(db_engine):
            logger.info("Database upgraded: added column %s", column)
        session_factory = create_session_factory(db_engine)

        face_engine = engine or build_engine(settings)
        faces = FaceService(
            face_engine,
            match_threshold=settings.match_threshold,
            match_gap=settings.match_gap,
            min_face_size=settings.min_face_size,
            max_image_side=settings.max_image_side,
            weights=settings.face_model_weights(),
            liveness=liveness if engine else build_liveness(settings),
            liveness_threshold=settings.liveness_threshold,
        )
        with session_factory() as db:
            PeopleService(db, faces, settings).reload_index()
            CaptureService(db, faces, settings).reload_index()
            first = AccountService(db, settings).ensure_first_account()
            if first:
                logger.info(
                    "Created the first admin account %r from FC_ADMIN_USERNAME", first.username
                )

        app.state.settings = settings
        app.state.db_engine = db_engine
        app.state.session_factory = session_factory
        app.state.faces = faces
        app.state.sightings = Sightings()
        app.state.liveness_memory = LivenessMemory()
        app.state.learning = LearningMemory()
        app.state.login_throttle = LoginThrottle()
        app.state.qr_signins = QrSignIns()
        app.state.stop_server = stop_server
        Updates(settings).clear_stale_request()

        if settings.kiosk_access == "open" and settings.public_url:
            logger.warning(
                "FC_PUBLIC_URL is set, so kiosks need pairing although FC_KIOSK_ACCESS=open. "
                "Set FC_KIOSK_ACCESS=paired to say so."
            )
        logger.info("Loaded %d face samples using %s", len(faces.index), faces.description)
        if faces.liveness_description:
            logger.info(
                "Photos and screens are refused: %s, below %.2f",
                faces.liveness_description,
                settings.liveness_threshold,
            )
        watcher = asyncio.create_task(
            _closing_watch(
                db_engine, session_factory, faces, settings, lambda: app.state.stop_server()
            )
        )
        app.state.website_link = WebsiteLink(session_factory, settings, app.state.login_throttle)
        linker = asyncio.create_task(app.state.website_link.run())
        yield
        watcher.cancel()
        linker.cancel()
        db_engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Face-recognition based access control for users and guests.",
        lifespan=lifespan,
    )
    app.add_middleware(
        _Sessions,
        secret_key=settings.resolved_secret_key(),
        session_cookie="fc_admin",
        max_age=settings.session_max_age_seconds,
        same_site="strict",
    )

    public_host = urlsplit(settings.public_url).hostname if settings.public_url else None

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        api_docs = request.url.path.startswith(API_DOCS)
        if not settings.allow_quick_tunnel and through_quick_tunnel(request):
            # A quick tunnel's address changes every start: publish with a named tunnel instead.
            if request.url.path.startswith("/api/"):
                body = {"detail": QUICK_TUNNEL_OFF, "code": "quick_tunnel_off", "params": {}}
                response = JSONResponse(body, status_code=403)
            else:
                response = HTMLResponse(QUICK_TUNNEL_OFF_PAGE, status_code=403)
            for header, value in SECURITY_HEADERS.items():
                response.headers.setdefault(header, value)
            return response
        if api_docs and not on_local_network(request):
            # The full list of endpoints is for whoever runs the server, not for the internet.
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if cross_site(request, settings):
            body = {
                "detail": "Another website tried to make this change. Open the admin panel at "
                "its own address and try again.",
                "code": "cross_site",
                "params": {},
            }
            return JSONResponse(body, status_code=403)
        response = await call_next(request)
        # The interactive API docs load Swagger/ReDoc from a CDN, so they skip the CSP.
        for header, value in SECURITY_HEADERS.items():
            if not (api_docs and header == "Content-Security-Policy"):
                response.headers.setdefault(header, value)
        if request.url.scheme == "https" and public_host and request.url.hostname == public_host:
            response.headers.setdefault("Strict-Transport-Security", HSTS)
        return response

    if settings.cors_origin_list:
        # Last added runs first: answers preflight requests before the rest.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
            allow_headers=["Content-Type", "Accept", "Accept-Language"],
            max_age=600,
        )

    @app.exception_handler(ServiceError)
    async def service_error_handler(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_body())

    @app.exception_handler(InvalidImageError)
    async def invalid_image_handler(_request: Request, exc: InvalidImageError) -> JSONResponse:
        body = {"detail": str(exc), "code": "invalid_image", "params": {}}
        return JSONResponse(status_code=422, content=body)

    app.include_router(kiosk.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(phones.router)
    app.include_router(phones.admin_router)
    app.include_router(messages.router)
    app.include_router(schedule.router)
    app.include_router(student.router)
    app.include_router(website.router)
    app.include_router(cards.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    _mount_frontend(app, WEB_DIR)
    return app


CLOSING_CHECK_SECONDS = 60


class _Sessions:
    """The signed admin session cookie, marked Secure whenever the request came over HTTPS.

    Through a Cloudflare Tunnel (or any proxy that sends X-Forwarded-Proto, with uvicorn's
    --proxy-headers) the cookie is never sent over plain HTTP, while the same server keeps
    working at http://<LAN address> on the workshop network.
    """

    def __init__(self, app: ASGIApp, **options) -> None:
        self.cookie = options["session_cookie"].encode() + b"="
        self.plain = SessionMiddleware(app, https_only=False, **options)
        self.secure = SessionMiddleware(app, https_only=True, **options)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        secure = scope["type"] in {"http", "websocket"} and scope.get("scheme") in {"https", "wss"}

        async def browser_session(message: Message) -> None:
            # A sign-in from the admin panel (`forget_on_close`) is kept only while the browser
            # runs: no Max-Age. The signature still expires after session_max_age_seconds.
            if message["type"] == "http.response.start" and scope.get("session", {}).get("tab"):
                message["headers"] = [
                    (name, _NO_MAX_AGE.sub(b"", value))
                    if name.lower() == b"set-cookie" and value.startswith(self.cookie)
                    else (name, value)
                    for name, value in message.get("headers", [])
                ]
            await send(message)

        await (self.secure if secure else self.plain)(scope, receive, browser_session)


_NO_MAX_AGE = re.compile(rb"Max-Age=\d+; ", re.I)


def stop_server() -> None:
    """Stop this process as Ctrl+C would, so uvicorn shuts down cleanly; scripts/serve.py then
    installs the update that was asked for and starts the server again."""
    signal.raise_signal(signal.SIGINT)
    # Should a connection keep the server from finishing, end it anyway.
    force = threading.Timer(30, os._exit, args=(0,))
    force.daemon = True
    force.start()


async def _closing_watch(
    db_engine, session_factory, faces: FaceService, settings: Settings, stop=stop_server
) -> None:
    """Every minute: note who is still in after midnight, sign out who never signed out (at the
    end of the night), delete unregistered faces past their retention period, save the daily
    data export and backup once the night is over, and update the server at night when that
    is on and nobody is in.

    Runs once at start-up (catches a server that was off at the time), then every minute.
    A failure is logged and retried next round; it never stops the server.
    """

    def run_once() -> tuple[list[str], list[str], int, Path | None, Path | None]:
        with session_factory() as db:
            # Late nights first, so someone signed out at the end of the night was noted.
            late = Presence(db, settings).note_late_nights()
            signed_out = Attendance(db, settings).auto_sign_out()
            purged = CaptureService(db, faces, settings).purge()
            photos = purge_photos(db, settings)
            if photos:
                logger.info("Deleted %d sign-in photo(s) past FC_ACCESS_PHOTO_DAYS", photos)
            exported = DataExport(db, settings).auto_export()
        backed_up = Backups(db_engine, settings).auto_backup()
        return late, signed_out, purged, exported, backed_up

    def update_due() -> bool:
        with session_factory() as db:
            return Updates(settings).due(db)

    while True:
        try:
            if await run_in_threadpool(update_due):
                await asyncio.sleep(1)
                stop()
                return
        except Exception:
            logger.exception("Checking for an update failed; will retry")
        try:
            late, signed_out, purged, exported, backed_up = await run_in_threadpool(run_once)
            if late:
                logger.warning("Still signed in after midnight: %s", ", ".join(late))
            if signed_out:
                logger.info("Signed out (never signed out): %s", ", ".join(signed_out))
            if purged:
                logger.info("Deleted %d unregistered face(s) past retention", purged)
            if exported:
                logger.info("Saved the daily data export: %s", exported)
            if backed_up:
                logger.info("Saved the daily backup: %s", backed_up)
        except Exception:
            logger.exception("Workshop watcher failed; will retry")
        await asyncio.sleep(CLOSING_CHECK_SECONDS)


def _mount_frontend(app: FastAPI, web_dir: Path) -> None:
    app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def kiosk_page() -> FileResponse:
        return FileResponse(web_dir / "index.html")

    @app.get("/admin", include_in_schema=False)
    def admin_page() -> FileResponse:
        return FileResponse(web_dir / "admin.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(web_dir / "assets/img/brand/favicon-64.png", media_type="image/png")


def run() -> None:  # pragma: no cover - CLI entry
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run("app.main:create_app", factory=True, host="0.0.0.0", port=8000)


if __name__ == "__main__":  # pragma: no cover
    run()
