"""Someone the kiosk keeps calling by another name, and what stops it.

With the fake engine a face is its colour (BGR), and how alike two faces are is the cosine of
their colours. Amy's registered face is RED and Ben's is GREEN. BEN_DIM is Ben in the dim
workshop: more like Amy's kiosk look AMY_DIM (0.62) than like Ben's own registered GREEN (0.43).
"""

import numpy as np
import pytest

from app.core.engine import DetectedFace, l2_normalize
from app.models import AccessEvent, FaceSample, Person, UnknownFace
from app.services.learning import SOURCE, KioskLearning, LearningMemory
from app.services.people import PeopleService
from tests.conftest import GREEN, RED, make_image, register, scan

AMY_DIM = (255, 0, 200)  # Amy at the kiosk at night: 0.62 with her RED, nothing like GREEN
BEN_DIM = (255, 120, 0)  # Ben at night: 0.71 with AMY_DIM, 0.43 with his own GREEN
BEN_PHOTO = (255, 130, 10)  # a photo of Ben taken at the kiosk


@pytest.fixture
def settings(settings):
    # The real default threshold and gap.
    return settings.model_copy(update={"match_threshold": 0.4, "match_gap": 0.05})


def _person(client, color, name):
    return register(client, color, full_name=name).json()["person"]["id"]


def _face(color) -> DetectedFace:
    vector = np.zeros(128, dtype=np.float32)
    vector[:3] = color
    thumbnail = np.zeros((112, 112, 3), dtype=np.uint8)
    return DetectedFace((0, 0, 160, 160), 0.99, l2_normalize(vector), thumbnail, clear=True)


def _learned(client, person_id):
    with client.app.state.session_factory() as db:
        return [s.id for s in db.get(Person, person_id).samples if s.source == SOURCE]


def _add(client, person_id, color, anyway=False):
    files = [("images", ("p.png", make_image(color), "image/png"))]
    data = {"anyway": "true"} if anyway else {}
    return client.post(f"/api/admin/people/{person_id}/samples", files=files, data=data)


def test_a_face_too_close_to_call_is_named_neither(admin_client):
    amy = _person(admin_client, RED, "Amy Lin")
    ben = _person(admin_client, GREEN, "Ben Wu")
    # A photo added to Ben that looks almost exactly like Amy (a mentor said it was him).
    assert _add(admin_client, ben, (0, 12, 255), anyway=True).status_code == 201

    result = scan(admin_client, RED, capture=True).json()
    assert result["status"] == "unsure" and result["person"] is None
    assert result["faces"][0]["capture"] is None  # not saved as a stranger either
    with admin_client.app.state.session_factory() as db:
        assert db.query(AccessEvent).count() == 0  # nobody signed in by a guess
        assert db.query(UnknownFace).count() == 0
    assert _learned(admin_client, amy) == []

    # A face clearly one of them is still named.
    assert scan(admin_client, GREEN).json()["person"]["id"] == ben


def test_learning_needs_the_registered_photos_to_agree(admin_client):
    amy = _person(admin_client, RED, "Amy Lin")
    ben = _person(admin_client, GREEN, "Ben Wu")
    # The kiosk learns Amy's night look: her registered photos agree it is her.
    assert scan(admin_client, AMY_DIM).json()["person"]["id"] == amy
    assert len(_learned(admin_client, amy)) == 1

    # Ben at night matches that learned look far better than his own photos, so the kiosk
    # names him Amy (his photos are too unlike him). It used to learn this frame as Amy too,
    # and from then on called Ben Amy for sure. Now Amy's registered photos do not agree
    # (Ben's are closer), so it is not learned.
    face = _face(BEN_DIM)
    with admin_client.app.state.session_factory() as db:
        learning = KioskLearning(
            db, admin_client.app.state.faces, admin_client.app.state.settings, LearningMemory()
        )
        match = admin_client.app.state.faces.index.search(face.embedding, 0.4)
        assert match.person_id == amy and match.gap >= 0.15  # sure, by the learned look
        assert not learning.worth_learning(amy, face, match.similarity)
    assert ben  # (Ben's own photos fix it: see the next test)


def test_a_learned_photo_of_someone_else_goes_once_their_own_photos_are_added(admin_client):
    amy = _person(admin_client, RED, "Amy Lin")
    ben = _person(admin_client, GREEN, "Ben Wu")
    # Ben's night look was learned as Amy's before learning checked the registered photos.
    faces = admin_client.app.state.faces
    with admin_client.app.state.session_factory() as db:
        sample = FaceSample(
            **faces.columns(_face(BEN_DIM).embedding),
            thumbnail=b"",
            detection_score=0.99,
            source=SOURCE,
            person_id=amy,
        )
        db.add(sample)
        db.commit()
        faces.index.add(sample.id, amy, _face(BEN_DIM).embedding, learned=True)
    assert scan(admin_client, BEN_DIM).json()["person"]["id"] == amy  # wrong, every time

    # A mentor adds a photo of Ben taken at the kiosk. It looks like "Amy" (her learned
    # sample), so they are asked first, and say it is Ben.
    refused = _add(admin_client, ben, BEN_PHOTO)
    assert refused.status_code == 409 and refused.json()["params"]["name"] == "Amy Lin"
    assert _add(admin_client, ben, BEN_PHOTO, anyway=True).status_code == 201

    # Amy's learned photo looks more like Ben's photos than hers: it is removed, and Ben is Ben.
    assert _learned(admin_client, amy) == []
    assert scan(admin_client, BEN_DIM).json()["person"]["id"] == ben


def test_misplaced_learned_photos_are_removed_at_start_up(admin_client):
    amy = _person(admin_client, RED, "Amy Lin")
    _person(admin_client, GREEN, "Ben Wu")
    state = admin_client.app.state
    with state.session_factory() as db:
        # A learned photo of Amy that is really Ben's face (0.99 with his GREEN).
        wrong = FaceSample(
            **state.faces.columns(_face((0, 255, 30)).embedding),
            thumbnail=b"",
            detection_score=0.99,
            source=SOURCE,
            person_id=amy,
        )
        db.add(wrong)
        db.commit()
        wrong_id = wrong.id
        PeopleService(db, state.faces, state.settings).reload_index()  # as at start-up
        assert db.get(FaceSample, wrong_id) is None
    assert wrong_id not in _learned(admin_client, amy)
