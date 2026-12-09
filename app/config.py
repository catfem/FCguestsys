"""Application settings, loaded from environment variables (prefix ``FC_``) or ``.env``."""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.liveness import DEFAULT_LIVENESS, DEFAULT_LIVENESS_THRESHOLD, parse_liveness
from app.core.recognizers import DEFAULT_WEIGHTS, parse_weights

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # .env is UTF-8 everywhere (it holds Chinese names); without this, Windows reads it in the
    # local code page and the names come out garbled.
    model_config = SettingsConfigDict(
        env_prefix="FC_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "8806 Workshop"
    team_number: str = "8806"
    team_name: str = "OLPDL"
    # Shown on the kiosk masthead; the _zh variant is used when the interface is in Chinese.
    location_name: str = "Our Lady of Providence High School · Robotics workshop"
    location_name_zh: str = "崇光高中 · 機器人工作室"
    # Interface language when a browser has not chosen one: "auto" follows the browser.
    default_language: Literal["auto", "en", "zh-Hant"] = "auto"

    # Workshop hours. Times are local to `timezone`.
    timezone: str = "Asia/Taipei"
    # Midnight by default. The workshop never closes on anyone: past closing time it stays open
    # until the last person signs out, and the mentors still there get a notification on their
    # phone (the app). A time before 06:00 belongs to the night after that day.
    closing_time: time = Field(
        time(0, 0),
        description="Past this, mentors still in are notified; the workshop stays open",
    )
    auto_sign_out: bool = True
    # When people who never signed out are signed out (their exit is still recorded at closing
    # time, so hours are not inflated). The end of the night, so that anyone still signed in
    # after midnight shows up as a late night first. An earlier time such as 21:15 signs people
    # out soon after closing instead, and late nights are then rarely seen.
    auto_sign_out_time: time = time(6, 0)
    # Classes: arriving more than this many minutes after a class starts is late, and leaving more
    # than this many minutes before it ends is leaving early.
    class_grace_minutes: int = Field(10, ge=0, le=120)
    # Unrecognised faces saved at the kiosk are deleted after this many days unless registered.
    unknown_retention_days: int = Field(30, ge=1, le=365)
    # The face behind each kiosk sign-in and sign-out is kept this many days, so admins can check
    # the name in the access log and mark a wrong one (0 keeps none).
    access_photo_days: int = Field(30, ge=0, le=365)

    # Data export: a ZIP of CSV files saved every morning in export_dir; this many are kept
    # (0 turns the automatic export off; the download on the System page always works).
    auto_export_days: int = Field(14, ge=0, le=365)
    export_dir: Path = PROJECT_ROOT / "data" / "exports"
    # Full backups (faces included; see services/backup.py): one saved every morning in
    # backup_dir, this many kept (0 turns them off; the download on the System page always works).
    auto_backup_days: int = Field(7, ge=0, le=365)
    backup_dir: Path = PROJECT_ROOT / "data" / "backups"
    # Updates (scripts/update.py, run by scripts/serve.py): the newest commit on update_branch of
    # update_repo (GitHub) whose CI passed. With auto_update the server installs it itself, from
    # update_time for two hours, on a night when nobody is in. The admin panel can turn that off
    # (its choice is kept in update_dir) and start an update at any time.
    auto_update: bool = True
    update_time: time = time(3, 0)
    update_repo: str = "catfem/FCguestsys"
    update_branch: str = "main"
    update_check_hours: int = Field(6, ge=1, le=168)
    update_dir: Path = PROJECT_ROOT / "data" / "update"
    # First day counted in "season" hours. Empty means 1 September of the current school year
    # (the FRC season runs from fall planning through the spring regionals).
    season_start: date | None = None

    # Storage
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'fcguestsys.db'}"
    models_dir: Path = PROJECT_ROOT / "models"
    detector_model: str = "face_detection_yunet_2023mar.onnx"
    recognizer_model: str = "face_recognition_sface_2021dec.onnx"
    # Recognition models and how much each counts (see app/core/recognizers.py). SFace always
    # runs; a model whose file is missing from models_dir is left out with a warning.
    face_models: str = DEFAULT_WEIGHTS
    # Telling real faces from photos and screens held up to the camera (app/core/liveness.py):
    # the anti-spoofing models and how much each counts ("off" turns it off), and the score
    # below which a face is taken for a photo. A model whose file is missing is left out.
    liveness_models: str = DEFAULT_LIVENESS
    liveness_threshold: float = Field(DEFAULT_LIVENESS_THRESHOLD, ge=0.0, le=1.0)

    # Recognition tuning
    # 0.50: on two test sets of kiosk-like frames (30 and 200 people), fewer than 1 visit in 100
    # (three scans) ends with a stranger or the wrong person named, or with nobody named; at
    # 0.40, 9-12% of strangers were named as someone. See "A third model?" in the README.
    match_threshold: float = Field(
        0.50, ge=0.0, le=1.0, description="Min cosine similarity for a match"
    )
    # The best match must be this far ahead of the next person to be named. A face almost as
    # like two people (someone whose own photos are too few or too unlike them, a look-alike) is
    # "unsure" instead of guessed: nobody is signed in by mistake and nothing is learned from
    # it. Learned photos that look this much more like someone else are removed. 0 turns it off.
    match_gap: float = Field(0.05, ge=0.0, le=0.5)
    # A sign-in or sign-out is recorded only once this many scans (separate frames, within 3 s)
    # named the same person: one odd frame cannot sign the wrong person in. The kiosk scans an
    # unnamed face back to back, so the second scan costs well under a second. 1: the first.
    kiosk_confirm_scans: int = Field(2, ge=1, le=5)
    detection_score_threshold: float = Field(0.85, ge=0.0, le=1.0)
    min_face_size: int = Field(60, ge=10, description="Min face width in pixels")
    max_image_side: int = Field(1280, ge=320, description="Larger images are downscaled first")
    kiosk_max_faces: int = Field(
        5, ge=1, le=10, description="Faces the kiosk recognises in one frame, largest first"
    )
    # Learn up to this many extra samples per person from confident matches at the kiosk, so
    # recognition keeps up with the room's own light, angles and changes (services/learning.py),
    # at most one per person every kiosk_learn_minutes. 0 turns learning off. A sample is about
    # 8 KB (a small photo and its embeddings): 100 people with 100 each is about 80 MB.
    kiosk_learned_samples: int = Field(100, ge=0, le=2000)
    kiosk_learn_minutes: int = Field(5, ge=0, le=1440)
    # A frame is learned only from a match at least this similar (never below match_threshold).
    # 0.60: on two test sets, no match from 0.60 up that was also well ahead of everyone else
    # was the wrong person.
    kiosk_learn_similarity: float = Field(0.60, ge=0.0, le=1.0)
    max_upload_bytes: int = 8 * 1024 * 1024

    # Access policy
    scan_cooldown_seconds: int = Field(15, ge=0)
    guest_pass_hours: int = Field(24, ge=1)
    require_user_approval: bool = False
    registration_samples: int = Field(5, ge=1, le=20)

    # Admin. FC_ADMIN_USERNAME/FC_ADMIN_PASSWORD only create the first account (an admin) when
    # there is none; after that, accounts and passwords are managed in the admin panel.
    admin_username: str = "admin"
    admin_password: str = "admin"
    secret_key: str = ""
    session_max_age_seconds: int = 8 * 60 * 60

    # Publishing beyond the workshop network (e.g. through a Cloudflare Tunnel).
    # public_url: the address people use, e.g. https://workshop.example.org (shown in the admin
    # panel and the installer summary). Cookies are marked Secure on every HTTPS request anyway.
    public_url: str = ""
    # Quick tunnels (temporary https://<words>.trycloudflare.com addresses from tunnel.sh) are
    # refused unless this is on: their address changes every start, so phones and kiosks lose the
    # server. A named tunnel with its own address is how to publish it; turn this on for a demo.
    allow_quick_tunnel: bool = False
    # "open": any browser that reaches the server can be a kiosk (fine on the school network).
    # "paired": only browsers a mentor set up as a kiosk, and the server's own screen. Use this
    # whenever the server is reachable from the internet: the kiosk shows names to any face.
    kiosk_access: Literal["open", "paired"] = "open"
    # Other websites whose pages may call this API from the browser (CORS), comma-separated, e.g.
    # "https://8806web.example.org", or "*" for any. Only what needs no sign-in (head counts,
    # kiosk settings) works from there: the admin cookie is never sent to another site.
    cors_origins: str = ""
    # The HTTPS certificate the installer made (--https). Phone-link QR codes carry its SHA-256,
    # so the app trusts this server without asking.
    tls_cert: Path = PROJECT_ROOT / "data" / "tls" / "cert.pem"

    @field_validator("cors_origins")
    @classmethod
    def _origins(cls, value: str) -> str:
        for origin in value.split(","):
            origin = origin.strip()
            if (
                origin
                and origin != "*"
                and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?", origin)
            ):
                raise ValueError(
                    f"FC_CORS_ORIGINS: {origin!r} is not an origin like https://example.org "
                    "(scheme and host, no path or trailing slash)."
                )
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @field_validator("season_start", mode="before")
    @classmethod
    def _blank_means_default(cls, value: object) -> object:
        """`FC_SEASON_START=` (empty, as in .env.example) means "use 1 September"."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("face_models")
    @classmethod
    def _known_face_models(cls, value: str) -> str:
        try:
            parse_weights(value)
        except ValueError as exc:
            raise ValueError(f"FC_FACE_MODELS: {exc}. Example: {DEFAULT_WEIGHTS}") from exc
        return value

    @field_validator("liveness_models")
    @classmethod
    def _known_liveness_models(cls, value: str) -> str:
        try:
            parse_liveness(value)
        except ValueError as exc:
            raise ValueError(
                f"FC_LIVENESS_MODELS: {exc}. Example: {DEFAULT_LIVENESS} (or off)"
            ) from exc
        return value

    @field_validator("update_repo")
    @classmethod
    def _repo_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
            raise ValueError("FC_UPDATE_REPO: use owner/name, e.g. catfem/FCguestsys")
        return value

    @field_validator("update_branch")
    @classmethod
    def _branch_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", value) or value.startswith(("-", "/")):
            raise ValueError("FC_UPDATE_BRANCH: a branch name such as main")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """Fail at start-up with a clear message rather than on the first scan."""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown time zone {value!r}; use a name like Asia/Taipei.") from exc
        return value

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def season_start_date(self, today: date | None = None) -> date:
        if self.season_start:
            return self.season_start
        today = today or datetime.now(self.tz).date()
        year = today.year if today.month >= 9 else today.year - 1
        return date(year, 9, 1)

    @property
    def detector_path(self) -> Path:
        return self.models_dir / self.detector_model

    @property
    def recognizer_path(self) -> Path:
        return self.models_dir / self.recognizer_model

    def face_model_weights(self) -> dict[str, float]:
        return parse_weights(self.face_models)

    def liveness_weights(self) -> dict[str, float]:
        return parse_liveness(self.liveness_models)

    def resolved_secret_key(self) -> str:
        """Return the configured secret, or a random one (sessions then reset on restart)."""
        if not self.secret_key:
            self.secret_key = secrets.token_urlsafe(32)
        return self.secret_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
