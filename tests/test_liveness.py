"""Photos and screens held up to the kiosk camera (app/core/liveness.py, FC_LIVENESS_MODELS).

FakeLiveness scores a face by its colour, as FakeEngine names it by its colour: a colour can be
made to look like a photo. The real models are checked at the end, when they are downloaded.
"""

from __future__ import annotations

import io
import logging
import pickle
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.liveness import (
    DEFAULT_LIVENESS,
    MINIFASNET_V1SE,
    MINIFASNET_V2,
    load_checker,
    parse_liveness,
    surroundings,
    training_box,
)
from app.main import build_liveness, create_app
from app.models import AccessEvent, FaceSample, Person, UnknownSample
from tests.conftest import (
    ADMIN,
    BLUE,
    GREEN,
    RED,
    FakeEngine,
    LanClient,
    make_image,
    register,
    scan,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import minifasnet

REAL, PHOTO = 0.97, 0.08


class FakeLiveness:
    """Real unless the face's colour is listed in `scores`."""

    def __init__(self) -> None:
        self.scores: dict[tuple[int, int, int], float] = {}

    def describe(self) -> str:
        return "Fake liveness"

    def score(self, image: np.ndarray, box) -> float:
        x, y, w, h = box
        colour = tuple(round(float(c)) for c in image[y : y + h, x : x + w].mean(axis=(0, 1)))
        return self.scores.get(colour, REAL)


@pytest.fixture
def liveness() -> FakeLiveness:
    return FakeLiveness()


@pytest.fixture
def kiosk(settings, liveness):
    with LanClient(create_app(settings, FakeEngine(), liveness)) as client:
        assert client.post("/api/auth/login", json=ADMIN).status_code == 200
        yield client


def _events(client, person_id):
    with client.app.state.session_factory() as db:
        events = db.query(AccessEvent).filter_by(person_id=person_id).order_by(AccessEvent.id)
        return [(e.granted, e.reason_code) for e in events]


def _count(client, model) -> int:
    with client.app.state.session_factory() as db:
        return db.query(model).count()


# ------------------------------------------------------------------ settings
def test_the_models_and_weights_are_read_from_the_setting():
    assert parse_liveness(DEFAULT_LIVENESS) == {"minifasnetv2": 0.25, "minifasnetv1se": 0.75}
    assert parse_liveness("off") == {} == parse_liveness(" None ")
    assert parse_liveness("minifasnetv1se") == {"minifasnetv1se": 1.0}
    with pytest.raises(ValueError, match="anti-spoofing model"):
        parse_liveness("sface:1")
    with pytest.raises(ValidationError, match="FC_LIVENESS_MODELS"):
        Settings(liveness_models="minifasnetv3:1")
    with pytest.raises(ValidationError):
        Settings(liveness_threshold=1.5)


def test_the_networks_see_the_face_and_what_is_around_it():
    # YuNet's box drawn as the detector the networks were trained with drew it.
    x, y, w, h = training_box((100, 100, 100, 120))
    assert (w, h) == pytest.approx((114, 103.2))
    assert x + w / 2 == pytest.approx(150) and y + h / 2 == pytest.approx(169)
    # 2.7 boxes around the face, inside the frame.
    assert surroundings(640, 480, (270, 190, 100, 100), 2.7) == (185, 105, 455, 375)
    # Near an edge the square moves inward rather than being cut off...
    assert surroundings(640, 480, (0, 0, 100, 100), 2.7) == (0, 0, 270, 270)
    # ... and where the frame is too small it shrinks to fit.
    left, top, right, bottom = surroundings(640, 480, (270, 140, 200, 200), 4.0)
    assert (top, bottom) == (0, 479) and right - left == 479


# ----------------------------------------------------------------- the kiosk
def test_a_photo_of_someone_does_not_sign_them_in(kiosk, liveness):
    amy = register(kiosk, RED, full_name="Amy").json()["person"]
    samples = _count(kiosk, FaceSample)
    liveness.scores[RED] = PHOTO  # Amy's photo on a phone

    first = scan(kiosk, RED).json()
    assert first["status"] == "spoof" and first["faces"][0]["liveness"] == PHOTO
    assert first["person"] is None and first["access"] is None  # not even her name
    assert _events(kiosk, amy["id"]) == []  # one frame is not enough to log it
    assert scan(kiosk, RED).json()["status"] == "spoof"
    assert _events(kiosk, amy["id"]) == [(False, "spoof")]  # two are
    assert scan(kiosk, RED).json()["status"] == "spoof"
    assert _events(kiosk, amy["id"]) == [(False, "spoof")]  # logged once
    with kiosk.app.state.session_factory() as db:
        assert db.get(Person, amy["id"]).is_inside is False
    assert _count(kiosk, FaceSample) == samples  # nothing learned from the photo

    log = kiosk.get("/api/admin/events").json()["items"]
    assert log[0]["reason_code"] == "spoof" and "photo or a screen" in log[0]["reason"]

    # Amy herself: her last few scans are averaged, so the photo's scores fade out first.
    del liveness.scores[RED]
    assert scan(kiosk, RED).json()["status"] == "spoof"
    real = scan(kiosk, RED).json()
    assert real["status"] == "recognized" and real["access"]["granted"] is True
    assert real["faces"][0]["liveness"] == REAL
    assert _events(kiosk, amy["id"]) == [(False, "spoof"), (True, None)]


def test_one_dark_frame_of_a_real_person_only_delays_them(kiosk, liveness):
    amy = register(kiosk, RED, full_name="Amy").json()["person"]
    liveness.scores[RED] = 0.3  # a dark, noisy frame
    assert scan(kiosk, RED).json()["status"] == "spoof"
    liveness.scores[RED] = 0.9
    assert scan(kiosk, RED).json()["access"]["granted"] is True  # (0.3 + 0.9) / 2 passes
    assert _events(kiosk, amy["id"]) == [(True, None)]  # and nothing was logged against her


def test_a_photo_of_a_stranger_is_not_saved_or_offered_registration(kiosk, liveness):
    liveness.scores[GREEN] = PHOTO
    result = scan(kiosk, GREEN, capture=True).json()
    assert result["status"] == "spoof" and result["capture"] is None
    assert _count(kiosk, UnknownSample) == 0
    # A real stranger is.
    real = scan(kiosk, BLUE, capture=True).json()
    assert real["status"] == "unknown" and real["capture"]["new"] is True


def test_a_photo_cannot_register_at_the_kiosk(kiosk, liveness):
    liveness.scores[BLUE] = PHOTO
    response = register(kiosk, BLUE, full_name="Not Here")
    assert response.status_code == 422 and response.json()["code"] == "spoof"
    assert _count(kiosk, Person) == 0
    # An admin adding someone from photos they upload is not a kiosk camera: no check.
    files = [("images", ("a.png", make_image(BLUE), "image/png"))]
    data = {"full_name": "From a file", "person_type": "user"}
    assert kiosk.post("/api/admin/people", data=data, files=files).status_code == 201


def test_the_system_page_shows_the_check(kiosk, client):
    system = kiosk.get("/api/admin/system").json()
    assert system["liveness"] == "Fake liveness" and system["liveness_threshold"] == 0.5


def test_without_the_check_nothing_changes(admin_client):
    register(admin_client, RED, full_name="Amy")
    result = scan(admin_client, RED).json()
    assert result["status"] == "recognized" and result["faces"][0]["liveness"] is None
    assert admin_client.get("/api/admin/system").json()["liveness"] is None


# ----------------------------------------------------------- loading models
def test_missing_models_are_left_out(tmp_path, caplog):
    settings = Settings(models_dir=tmp_path)
    with caplog.at_level(logging.WARNING, logger="fcguestsys"):
        assert build_liveness(settings) is None
    assert "cannot tell photos and screens from faces" in caplog.text
    assert build_liveness(Settings(models_dir=tmp_path, liveness_models="off")) is None
    assert load_checker(tmp_path, {}) == (None, [])


# --------------------------------------------------------------- converter
def test_the_converter_only_reads_plain_weights(tmp_path):
    class Payload:
        def __reduce__(self):
            return (print, ("this must never run",))

    weights = tmp_path / "evil.pth"
    data = io.BytesIO()
    for item in (0x1950A86A20F9469CFC6C, 1001, {}, {"conv.weight": Payload()}):
        pickle.dump(item, data)
    weights.write_bytes(data.getvalue())
    with pytest.raises(pickle.UnpicklingError, match="unexpected object"):
        minifasnet.load_state_dict(weights)

    weights.write_bytes(pickle.dumps("not torch"))
    with pytest.raises(ValueError, match="not a PyTorch weights file"):
        minifasnet.load_state_dict(weights)


def test_protobuf_numbers():
    assert minifasnet._varint(1) == b"\x01"
    assert minifasnet._varint(300) == b"\xac\x02"
    assert minifasnet._varint(-1) == b"\xff" * 9 + b"\x01"  # int64, two's complement


# --------------------------------------------------------------- real models
settings = Settings()
HAS_MODELS = (
    all((settings.models_dir / spec.file).is_file() for spec in (MINIFASNET_V2, MINIFASNET_V1SE))
    and settings.detector_path.is_file()
)


def _phone(photo: np.ndarray) -> np.ndarray:
    """The photo on a phone held up in front of a plain wall, in a 640 x 480 frame."""
    frame = cv2.GaussianBlur(np.full((480, 640, 3), (150, 160, 170), np.uint8), (0, 0), 9)
    screen = cv2.resize(photo, (220, 220 * photo.shape[0] // photo.shape[1]))[:300]
    phone = np.full((screen.shape[0] + 24, 244, 3), 20, np.uint8)
    phone[12:-12, 12:-12] = screen
    y, x = (480 - phone.shape[0]) // 2, (640 - phone.shape[1]) // 2
    frame[y : y + phone.shape[0], x : x + phone.shape[1]] = phone
    return frame


@pytest.mark.skipif(not HAS_MODELS, reason="anti-spoofing models not downloaded")
def test_the_real_models_tell_a_face_from_a_phone_screen():
    checker = build_liveness(settings)
    assert checker.describe() == "MiniFASNetV2 25% + MiniFASNetV1SE 75%"
    url = "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/lena.jpg"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = response.read()
    except OSError as exc:  # pragma: no cover - depends on network
        pytest.skip(f"sample photo unavailable: {exc}")
    lena = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    detector = cv2.FaceDetectorYN.create(str(settings.detector_path), "", (320, 320), 0.8)

    def face_box(image):
        detector.setInputSize((image.shape[1], image.shape[0]))
        _, found = detector.detect(image)
        return max(found, key=lambda row: row[2] * row[3])[:4]

    assert checker.score(lena, face_box(lena)) > 0.9  # the camera's frame of her
    phone = _phone(lena)
    assert checker.score(phone, face_box(phone)) < 0.2  # her photo on a phone
