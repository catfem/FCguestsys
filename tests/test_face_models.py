"""Several recognition models weighed together (app/core/recognizers.py, FC_FACE_MODELS).

TwoModelEngine is the fake colour engine with a second "model" (a stand-in for MobileFaceNet:
the colour in another order, plus brightness), computed from the aligned face like the real one,
so that faces saved before it was on can get it from their photo.
"""

from dataclasses import replace

import numpy as np
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core import FaceService
from app.core.engine import l2_normalize
from app.core.recognizers import (
    MOBILEFACENET,
    REFERENCE_THRESHOLD,
    SFACE,
    Fusion,
    parse_weights,
    weights_for,
)
from app.main import create_app
from app.models import FaceSample, UnknownSample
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

EXTRA = replace(MOBILEFACENET, dim=4)


class TwoModelEngine(FakeEngine):
    name = "Fake two-model engine"
    models = (SFACE, EXTRA)

    def __init__(self) -> None:
        super().__init__()
        self.computed = 0  # extra embeddings computed from saved photos

    def analyze(self, image, min_width=0):
        return [
            replace(face, embedding=np.concatenate([face.embedding, _extra(face.thumbnail)]))
            for face in super().analyze(image, min_width)
        ]

    def extra_embedding(self, aligned):
        self.computed += 1
        return _extra(aligned)


def _extra(thumbnail: np.ndarray) -> np.ndarray:
    blue, green, red = thumbnail.reshape(-1, 3).mean(axis=0)
    return l2_normalize(np.array([red, green, blue, 128.0]))


def _capture(client, color):
    files = {"image": ("frame.png", make_image(color), "image/png")}
    return client.post("/api/kiosk/scan", data={"capture": "true"}, files=files).json()


def _rows(client, model):
    with client.app.state.session_factory() as db:
        return [(row.extra_models, row.extra_embeddings) for row in db.query(model)]


# ------------------------------------------------------------------- weights
def test_weights_are_read_from_the_setting():
    assert parse_weights("sface:0.3, MobileFaceNet: 0.7") == {"sface": 0.3, "mobilefacenet": 0.7}
    assert parse_weights("mobilefacenet") == {"mobilefacenet": 1.0}
    for bad in ("arcface:1", "sface:lots", "sface:0", "sface:-1", ""):
        with pytest.raises(ValueError):
            parse_weights(bad)
    with pytest.raises(ValidationError, match="FC_FACE_MODELS"):
        Settings(face_models="sface:1,arcface:1")


def test_a_model_that_is_not_loaded_counts_nothing():
    assert weights_for((SFACE, MOBILEFACENET), {"sface": 0.3, "mobilefacenet": 0.7}) == [0.3, 0.7]
    assert weights_for((SFACE,), {"sface": 0.3, "mobilefacenet": 0.7}) == [0.3]
    # Only MobileFaceNet weighted, but its file is missing: SFace does it all.
    assert weights_for((SFACE,), {"mobilefacenet": 1}) == [1.0]


def test_scores_are_put_on_sface_scale_then_weighed():
    one = Fusion([(SFACE, 0.3)])
    assert one.scale is None and one.offset == 0  # a single model: plain cosine
    assert Fusion().scale is None

    fusion = Fusion([(SFACE, 0.3), (MOBILEFACENET, 0.7)])
    assert fusion.weights == pytest.approx({"sface": 0.3, "mobilefacenet": 0.7})
    assert fusion.describe() == "SFace 30% + MobileFaceNet 70%"
    rng = np.random.default_rng(0)
    face = np.concatenate([l2_normalize(rng.normal(size=128)), l2_normalize(rng.normal(size=512))])
    assert fusion.similarity(face, face) == pytest.approx(1.0, abs=1e-5)  # a perfect match

    def pair(sface_cosine, mbf_cosine):
        # Two faces whose blocks have the given cosines.
        a = np.zeros(640, dtype=np.float32)
        a[0] = a[128] = 1
        b = np.zeros(640, dtype=np.float32)
        b[0], b[1] = sface_cosine, np.sqrt(1 - sface_cosine**2)
        b[128], b[129] = mbf_cosine, np.sqrt(1 - mbf_cosine**2)
        return fusion.similarity(a, b)

    # Each model at its own threshold: exactly at the match threshold.
    assert pair(REFERENCE_THRESHOLD, MOBILEFACENET.threshold) == pytest.approx(REFERENCE_THRESHOLD)
    # SFace unsure, MobileFaceNet sure: a match; the other way round, mostly MobileFaceNet's say.
    assert pair(0.35, 0.45) > REFERENCE_THRESHOLD > pair(0.6, 0.1)
    # A model with no weight changes nothing.
    sface_only = Fusion([(SFACE, 1), (MOBILEFACENET, 0)])
    assert sface_only.describe() == "SFace"
    a, b = face.copy(), face.copy()
    b[128:] = -b[128:]
    assert sface_only.similarity(a, b) == pytest.approx(1.0, abs=1e-5)


# -------------------------------------------------------------- the server
@pytest.fixture
def two_models(settings):
    with LanClient(create_app(settings, TwoModelEngine())) as client:
        assert client.post("/api/auth/login", json=ADMIN).status_code == 200
        yield client


def test_both_models_are_saved_with_each_face_and_weighed(two_models):
    faces: FaceService = two_models.app.state.faces
    assert faces.description == "Fake two-model engine + SFace 30% + MobileFaceNet 70%"
    assert two_models.get("/api/admin/system").json()["engine"] == faces.description

    red = register(two_models, RED, full_name="Amy").json()["person"]
    rows = _rows(two_models, FaceSample)
    assert len(rows) == 3
    assert all(models == "mobilefacenet" and len(blob) == 4 * 4 for models, blob in rows)
    with two_models.app.state.session_factory() as db:
        assert all(len(s.embedding) == 128 * 4 for s in db.query(FaceSample))  # SFace's, as ever

    result = scan(two_models, RED).json()
    assert result["person"]["id"] == red["id"] and result["similarity"] == pytest.approx(1.0)
    assert scan(two_models, GREEN).json()["status"] == "unknown"

    # A stranger saved, then registered from the saved photo: both models come along.
    token = _capture(two_models, BLUE)["capture"]["token"]
    assert _rows(two_models, UnknownSample)[0][0] == "mobilefacenet"
    data = {"full_name": "Kai", "person_type": "guest", "capture_token": token}
    assert two_models.post("/api/kiosk/register", data=data).status_code == 201
    assert len(_rows(two_models, FaceSample)) == 4
    assert all(models == "mobilefacenet" for models, _ in _rows(two_models, FaceSample))
    assert scan(two_models, BLUE).json()["person"]["full_name"] == "Kai"
    assert two_models.app.state.faces.engine.computed == 0  # nothing had to be filled in


def test_faces_saved_before_a_model_was_on_get_it_from_their_photo(settings):
    with LanClient(create_app(settings, FakeEngine())) as one_model:
        amy = register(one_model, RED, full_name="Amy").json()["person"]
        stranger = _capture(one_model, BLUE)["capture"]
        assert {m for m, _ in _rows(one_model, FaceSample) + _rows(one_model, UnknownSample)} == {
            None
        }

    engine = TwoModelEngine()
    with LanClient(create_app(settings, engine)) as two_models:
        assert engine.computed == 3 + 1  # Amy's three photos and the stranger's one, at start
        rows = _rows(two_models, FaceSample) + _rows(two_models, UnknownSample)
        assert {models for models, _ in rows} == {"mobilefacenet"}
        assert scan(two_models, RED).json()["person"]["id"] == amy["id"]
        again = _capture(two_models, BLUE)["capture"]
        assert again["token"] == stranger["token"] and again["new"] is False  # still known

    engine = TwoModelEngine()
    with LanClient(create_app(settings, engine)):
        assert engine.computed == 0  # kept from last time

    # Back to one model (say the file went missing): everything still works.
    with LanClient(create_app(settings, FakeEngine())) as one_model:
        assert scan(one_model, RED).json()["person"]["id"] == amy["id"]
        assert {m for m, _ in _rows(one_model, FaceSample)} == {"mobilefacenet"}  # kept


def test_a_model_without_weight_is_not_used(settings):
    settings = settings.model_copy(update={"face_models": "sface:1"})
    with LanClient(create_app(settings, TwoModelEngine())) as client:
        faces: FaceService = client.app.state.faces
        assert faces.fusion.describe() == "SFace"
        assert faces.fusion.weights == {"sface": 1.0, "mobilefacenet": 0.0}
