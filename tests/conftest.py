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
    """Every vertical stripe of one colour is a face; black stripes are empty background.

    A solid image is one face filling the frame; `make_group_image` puts several side by side.
    """

    name = "Fake colour engine"

    def __init__(self) -> None:
        # Colours (BGR) whose faces count as unclear: turned away or blurred.
        self.unclear: set[tuple[int, int, int]] = set()

    def analyze(self, image: np.ndarray, min_width: int = 0) -> list[DetectedFace]:
        height, width = image.shape[:2]
        columns = image.mean(axis=0)  # one colour per column
        changes = np.flatnonzero(np.abs(np.diff(columns, axis=0)).max(axis=1) > 8) + 1
        faces = []
        for start, end in zip([0, *changes], [*changes, width], strict=True):
            mean = columns[start:end].mean(axis=0)
            if mean.max() < 10:
                continue
            vector = np.zeros(128, dtype=np.float32)
            vector[:3] = mean
            faces.append(
                DetectedFace(
                    box=(int(start), 0, int(end - start), height),
                    score=0.99,
                    embedding=l2_normalize(vector),
                    thumbnail=cv2.resize(image[:, start:end], (112, 112)),
                    clear=tuple(round(float(c)) for c in mean) not in self.unclear,
                )
            )
        return faces


def make_image(color: tuple[int, int, int], size: int = 160) -> bytes:
    """A solid BGR image encoded as PNG."""
    image = np.full((size, size, 3), color, dtype=np.uint8)
    ok, buffer = cv2.imencode(".png", image)
    assert ok
    return buffer.tobytes()


def make_stripes(stripes: list[tuple[tuple[int, int, int], int]], height: int = 160) -> bytes:
    """Faces side by side for the fake engine: (colour, width in pixels) per stripe."""
    image = np.concatenate([np.full((height, w, 3), c, dtype=np.uint8) for c, w in stripes], axis=1)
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
        backup_dir=tmp_path / "backups",
        update_dir=tmp_path / "update",
        auto_update=False,  # a test server never stops itself to update
        # Most tests scan once and expect a decision; tests of the agreement rule set 2.
        kiosk_confirm_scans=1,
    )


# A browser on the workshop network: with FC_KIOSK_ACCESS=open it may be a kiosk without pairing
# (from anywhere else, or through a tunnel, pairing is always needed).
LAN = ("192.168.1.50", 50000)


class LanClient(TestClient):
    """The test client, at a workshop-network address (TestClient's own is "testclient")."""

    def __init__(self, app, *args, client: tuple[str, int] = LAN, **kwargs) -> None:
        super().__init__(app, *args, client=client, **kwargs)


@pytest.fixture
def client(settings) -> Iterator[TestClient]:
    with LanClient(create_app(settings, FakeEngine())) as test_client:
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


def scan(client: TestClient, color, mode="auto", capture=False, camera=None):
    """Scan a one-face frame of `color`, or a frame from `make_stripes` (bytes). `camera`: the
    name of the kiosk camera that took it."""
    image = color if isinstance(color, bytes) else make_image(color)
    files = {"image": ("frame.png", image, "image/png")}
    data = {"mode": mode, "capture": str(capture).lower()}
    if camera is not None:
        data["camera"] = camera
    return client.post("/api/kiosk/scan", data=data, files=files)
