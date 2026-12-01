"""Application settings, loaded from environment variables (prefix ``FC_``) or ``.env``."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FC_", env_file=".env", extra="ignore")

    app_name: str = "FCguestsys"
    location_name: str = Field("Main entrance", description="Shown on the kiosk masthead")
    # Interface language when a browser has not chosen one: "auto" follows the browser.
    default_language: Literal["auto", "en", "zh-Hant"] = "auto"

    # Storage
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'fcguestsys.db'}"
    models_dir: Path = PROJECT_ROOT / "models"
    detector_model: str = "face_detection_yunet_2023mar.onnx"
    recognizer_model: str = "face_recognition_sface_2021dec.onnx"

    # Recognition tuning
    match_threshold: float = Field(
        0.40, ge=0.0, le=1.0, description="Min cosine similarity for a match"
    )
    detection_score_threshold: float = Field(0.85, ge=0.0, le=1.0)
    min_face_size: int = Field(60, ge=10, description="Min face width in pixels")
    max_image_side: int = Field(1280, ge=320, description="Larger images are downscaled first")
    max_upload_bytes: int = 8 * 1024 * 1024

    # Access policy
    scan_cooldown_seconds: int = Field(15, ge=0)
    guest_pass_hours: int = Field(24, ge=1)
    require_user_approval: bool = False
    registration_samples: int = Field(5, ge=1, le=20)

    # Admin
    admin_username: str = "admin"
    admin_password: str = "admin"
    secret_key: str = ""
    session_max_age_seconds: int = 8 * 60 * 60

    @property
    def detector_path(self) -> Path:
        return self.models_dir / self.detector_model

    @property
    def recognizer_path(self) -> Path:
        return self.models_dir / self.recognizer_model

    def resolved_secret_key(self) -> str:
        """Return the configured secret, or a random one (sessions then reset on restart)."""
        if not self.secret_key:
            self.secret_key = secrets.token_urlsafe(32)
        return self.secret_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
