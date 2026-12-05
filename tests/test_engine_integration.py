"""End-to-end checks of the real YuNet + SFace (+ MobileFaceNet, when downloaded) models.

Skipped when the ONNX models are not downloaded or the sample photos cannot be fetched.
"""

import logging
import urllib.request

import cv2
import numpy as np
import pytest

from app.config import Settings
from app.core import FaceService
from app.core.recognizers import MOBILEFACENET
from app.main import build_engine

SAMPLES = "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/"

settings = Settings()
pytestmark = pytest.mark.skipif(
    not (settings.detector_path.is_file() and settings.recognizer_path.is_file()),
    reason="face models not downloaded (run scripts/download_models.py)",
)


HAS_MOBILEFACENET = (settings.models_dir / MOBILEFACENET.file).is_file()


@pytest.fixture(scope="module")
def faces() -> FaceService:
    """As the server runs: the models FC_FACE_MODELS weighs (the default), those downloaded."""
    return FaceService(
        build_engine(settings),
        match_threshold=settings.match_threshold,
        min_face_size=20,
        weights=settings.face_model_weights(),
    )


@pytest.fixture(scope="module")
def photos(tmp_path_factory) -> dict[str, bytes]:
    out = {}
    for name in ("lena.jpg", "messi5.jpg"):
        try:
            with urllib.request.urlopen(SAMPLES + name, timeout=10) as response:
                out[name] = response.read()
        except OSError as exc:  # pragma: no cover - depends on network
            pytest.skip(f"sample photo unavailable: {exc}")
    return out


def _encode(image: np.ndarray) -> bytes:
    return cv2.imencode(".jpg", image)[1].tobytes()


def test_blank_image_has_no_face(faces):
    blank = np.full((240, 320, 3), 127, dtype=np.uint8)
    assert faces.primary_face(blank) is None


def test_same_person_matches_and_different_person_does_not(faces, photos):
    lena = faces.load_image(photos["lena.jpg"])
    enrolled = faces.primary_face(lena)
    assert enrolled is not None and enrolled.embedding.shape == (128 + 512 * HAS_MOBILEFACENET,)
    faces.index.add(1, person_id=1, embedding=enrolled.embedding)

    # Same person, different scale and mirrored.
    variant = cv2.flip(cv2.resize(lena, None, fx=0.7, fy=0.7), 1)
    result = faces.identify(_encode(variant))
    assert result.match is not None and result.match.person_id == 1

    other = faces.identify(photos["messi5.jpg"])
    assert other.face is not None
    assert other.match is None


def test_locate_finds_the_same_face_as_analyze(faces, photos):
    image = faces.load_image(photos["messi5.jpg"])
    located, size = faces.locate(_encode(image))
    analyzed = faces.engine.analyze(image)
    assert size == (image.shape[1], image.shape[0])
    assert {f.box for f in located} == {f.box for f in analyzed}
    assert located == sorted(located, key=lambda f: f.box[2] * f.box[3], reverse=True)


def test_a_face_smeared_by_walking_is_not_clear(faces, photos):
    """The kiosk only takes a clear face for a stranger: frontal and in focus."""
    lena = faces.load_image(photos["lena.jpg"])
    assert faces.primary_face(lena).clear
    smear = np.zeros((31, 31), dtype=np.float32)
    smear[15, :] = 1 / 31  # walking fast past the camera: still found, no longer recognisable
    smeared = faces.primary_face(cv2.filter2D(lena, -1, smear))
    assert smeared is not None and not smeared.clear


def _dim_webcam_frame(photo: np.ndarray, face_width: int) -> np.ndarray:
    """A 960x540 frame from a cheap webcam in a dim room: the face small, dark, soft and noisy."""
    found = cv2.FaceDetectorYN.create(str(settings.detector_path), "", photo.shape[1::-1], 0.7)
    _, rows = found.detect(photo)
    x, y, w, h = rows[0][:4]
    half = w * 1.1
    cx, cy = x + w / 2, y + h / 2
    head = photo[int(cy - half * 1.2) : int(cy + half * 1.2), int(cx - half) : int(cx + half)]
    head = cv2.resize(
        head, None, fx=face_width / w, fy=face_width / w, interpolation=cv2.INTER_AREA
    )
    frame = np.full((540, 960, 3), 72, dtype=np.float32)
    top, left = 270 - head.shape[0] // 2, 480 - head.shape[1] // 2
    frame[top : top + head.shape[0], left : left + head.shape[1]] = head
    frame = cv2.GaussianBlur(frame * 0.3, (0, 0), 1.9)
    frame += np.random.default_rng(8806).normal(0, 10, frame.shape)
    return np.clip(frame, 0, 255).astype(np.uint8)


def test_every_face_with_a_box_is_found_by_the_scan(faces, photos):
    """In a dim, noisy frame the full-size detector can miss a face the kiosk's live box (a
    smaller frame) sees; the scan also looks at the box's sizes, so it finds and names it."""
    lena = faces.load_image(photos["lena.jpg"])
    enrolled = faces.primary_face(lena)
    scanned = _dim_webcam_frame(lena, face_width=150)
    tracker = cv2.resize(scanned, (640, 360), interpolation=cv2.INTER_AREA)

    boxes, _ = faces.locate(_encode(tracker))
    assert len(boxes) == 1  # the live box sees the face...
    engine = faces.engine
    with engine._lock:  # ... the full-size pass alone does not (how scans used to look)
        engine._detector.setInputSize((960, 540))
        assert engine._detector.detect(scanned)[1] is None

    found = engine.analyze(scanned)
    assert len(found) == 1
    x, y, w, h = found[0].box
    bx, by, bw, bh = (v * 1.5 for v in boxes[0].box)  # the box in the scan's pixels
    assert abs((x + w / 2) - (bx + bw / 2)) < w / 3 and abs((y + h / 2) - (by + bh / 2)) < h / 3
    similarity = faces.similarity(found[0].embedding, enrolled.embedding)
    assert similarity >= settings.match_threshold  # and it is still Lena


@pytest.mark.skipif(not HAS_MOBILEFACENET, reason="MobileFaceNet not downloaded")
def test_sface_and_mobilefacenet_are_weighed_together(faces, photos):
    assert faces.description == "OpenCV YuNet + SFace 30% + MobileFaceNet 70%"
    lena = faces.primary_face(faces.load_image(photos["lena.jpg"]))
    assert faces.similarity(lena.embedding, lena.embedding) == pytest.approx(1.0, abs=1e-4)
    # The dim webcam frame of Lena: both models see her, and their weighed score is Lena's.
    dim = faces.primary_face(_dim_webcam_frame(faces.load_image(photos["lena.jpg"]), 150))
    sface_only = float(dim.embedding[:128] @ lena.embedding[:128])
    mobilefacenet = float(dim.embedding[128:] @ lena.embedding[128:])
    assert sface_only >= settings.match_threshold
    assert mobilefacenet >= MOBILEFACENET.threshold
    assert faces.similarity(dim.embedding, lena.embedding) >= settings.match_threshold
    # Messi is not Lena under either model, nor weighed together.
    messi_photo = faces.load_image(photos["messi5.jpg"])
    messi = faces.primary_face(cv2.resize(messi_photo, None, fx=3, fy=3))
    assert faces.similarity(messi.embedding, lena.embedding) < settings.match_threshold - 0.2


def test_a_missing_or_broken_model_is_left_out(tmp_path, caplog):
    for model in (settings.detector_model, settings.recognizer_model):
        (tmp_path / model).symlink_to(settings.models_dir / model)
    local = settings.model_copy(update={"models_dir": tmp_path})
    with caplog.at_level(logging.WARNING, logger="fcguestsys"):
        assert [m.name for m in build_engine(local).models] == ["sface"]
    assert "MobileFaceNet (w600k_mbf.onnx) is not in" in caplog.text

    caplog.clear()
    (tmp_path / MOBILEFACENET.file).write_bytes(b"not a model")
    with caplog.at_level(logging.WARNING, logger="fcguestsys"):
        assert [m.name for m in build_engine(local).models] == ["sface"]
    assert "Could not load w600k_mbf.onnx" in caplog.text
