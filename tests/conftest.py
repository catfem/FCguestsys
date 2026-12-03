"""Test fixtures. A deterministic fake engine replaces the ONNX models so tests run anywhere.

The fake treats an image's average colour as its "identity": two images of the same colour
are the same person, different primary colours are different people, and a black image
contains no face.
"""

from __future__ import annotations

from collections.abc import Iterator

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.engine import DetectedFace, l2_normalize
from app.main import create_app

ADMIN = {"username": "admin", "password": "s3cret-pass"}


class FakeEngine:
    name = "Fake colour engine"

    def analyze(self, image: np.ndarray) -> list[DetectedFace]:
        mean = image.reshape(-1, 3).mean(axis=0)
        if mean.max() < 10:
            return []
        height, width = image.shape[:2]
        vector = np.zeros(128, dtype=np.float32)
        vector[:3] = mean
        return [
            DetectedFace(
                box=(0, 0, width, height),
                score=0.99,
                embedding=l2_normalize(vector),
                thumbnail=cv2.resize(image, (112, 112)),
            )
        ]


def make_image(color: tuple[int, int, int], size: int = 160) -> bytes:
    """A solid BGR image encoded as PNG."""
    image = np.full((size, size, 3), color, dtype=np.uint8)
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    return buffer.tobytes()


RED = (0, 0, 255)
GREEN = (0, 255, 0)
BLUE = (255, 0, 0)
BLACK = (0, 0, 0)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        admin_username=ADMIN["username"],
        admin_password=ADMIN["password"],
        secret_key="test-secret",
        scan_cooldown_seconds=15,
        min_face_size=60,
        match_threshold=0.9,
        export_dir=tmp_path / "exports",
    )


@pytest.fixture
def client(settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings, FakeEngine())) as test_client:
        yield test_client


@pytest.fixture
def admin_client(client) -> TestClient:
    response = client.post("/api/auth/login", json=ADMIN)
    assert response.status_code == 200
    return client


def register(client: TestClient, color, person_type="user", **fields):
    data = {"person_type": person_type, "full_name": "Test Person", **fields}
    files = [("images", (f"f{i}.png", make_image(color), "image/png")) for i in range(3)]
    return client.post("/api/kiosk/register", data=data, files=files)


def scan(client: TestClient, color, mode="auto"):
    files = {"image": ("frame.png", make_image(color), "image/png")}
    return client.post("/api/kiosk/scan", data={"mode": mode}, files=files)
