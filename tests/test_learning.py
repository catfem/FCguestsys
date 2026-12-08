"""The kiosk learns extra samples of people from confident matches (services/learning.py).

With the fake engine a face is its colour: (0, 180, 255) is a darker, greener view of RED's
person, close enough to be them for sure (0.82) but not a copy of their photos.
"""

from datetime import timedelta

import numpy as np
import pytest

from app.config import Settings
from app.core.engine import DetectedFace, l2_normalize
from app.models import FaceSample, Person, utcnow
from app.services.learning import KioskLearning, LearningMemory
from tests.conftest import GREEN, RED, register, scan

NEW_LOOK = (0, 180, 255)  # RED's person in other light: 0.82 with RED, 0.58 with GREEN
LOOK_ALIKE = (0, 230, 255)  # 0.74 with RED but 0.67 with GREEN: too close to tell
WEAK = (220, 0, 140)  # 0.54 with RED: recognised, but not sure enough to learn from


@pytest.fixture
def settings(settings):
    # The real default threshold, so there is room between "recognised" and "a copy".
    return settings.model_copy(update={"match_threshold": 0.4})


def _person(client, color, name):
    person = register(client, color, full_name=name).json()["person"]
    return person["id"]


def _samples(admin_client, person_id):
    return admin_client.get(f"/api/admin/people/{person_id}").json()["samples"]


def test_a_confident_new_look_is_learned_and_shown_as_from_the_kiosk(admin_client):
    red = _person(admin_client, RED, "Amy Lin")
    _person(admin_client, GREEN, "Ben Wu")
    before = _samples(admin_client, red)
    assert {s["source"] for s in before} == {"registered"}

    first = scan(admin_client, NEW_LOOK).json()
    assert first["status"] == "recognized" and first["similarity"] < 0.85

    samples = _samples(admin_client, red)
    assert len(samples) == len(before) + 1
    assert samples[-1]["source"] == "kiosk"
    detail = admin_client.get(f"/api/admin/people/{red}").json()
    assert detail["photo_sample_id"] == before[0]["id"]  # the avatar stays a registered photo
    # From now on that look is known: it matches the learned sample exactly.
    assert scan(admin_client, NEW_LOOK).json()["similarity"] == pytest.approx(1.0)


def test_nothing_is_learned_from_doubtful_or_needless_frames(admin_client):
    red = _person(admin_client, RED, "Amy Lin")
    _person(admin_client, GREEN, "Ben Wu")
    count = len(_samples(admin_client, red))

    assert scan(admin_client, LOOK_ALIKE).json()["person"]["id"] == red
    assert scan(admin_client, WEAK).json()["person"]["id"] == red
    assert scan(admin_client, RED).json()["similarity"] == pytest.approx(1.0)  # a copy
    admin_client.app.state.faces.engine.unclear.add(NEW_LOOK)  # turned away or blurred
    assert scan(admin_client, NEW_LOOK).json()["person"]["id"] == red
    assert len(_samples(admin_client, red)) == count

    # Nor from someone who is not allowed in.
    admin_client.app.state.faces.engine.unclear.clear()
    admin_client.patch(f"/api/admin/people/{red}", json={"status": "disabled"})
    assert scan(admin_client, NEW_LOOK).json()["access"]["granted"] is False
    assert len(_samples(admin_client, red)) == count


def test_learning_can_be_turned_off(client):
    client.app.state.settings.kiosk_learned_samples = 0
    red = _person(client, RED, "Amy Lin")
    scan(client, NEW_LOOK)
    with client.app.state.session_factory() as db:
        assert db.get(Person, red).samples[-1].source is None


def _face(color) -> DetectedFace:
    vector = np.zeros(128, dtype=np.float32)
    vector[:3] = color
    thumbnail = np.zeros((112, 112, 3), dtype=np.uint8)
    return DetectedFace((0, 0, 160, 160), 0.99, l2_normalize(vector), thumbnail, clear=True)


def test_one_sample_an_hour_and_a_few_per_person(client):
    """At most one learned sample per person every FC_KIOSK_LEARN_MINUTES (an hour here), and
    FC_KIOSK_LEARNED_SAMPLES in all: then a new look replaces the learned sample most like it.
    Registered photos stay."""
    settings = client.app.state.settings
    settings.kiosk_learned_samples = 2
    settings.kiosk_learn_minutes = 60
    faces = client.app.state.faces
    red = _person(client, RED, "Amy Lin")
    _person(client, GREEN, "Ben Wu")
    look_a, look_b, look_c = (0, 180, 255), (60, 150, 255), (150, 60, 255)  # c is most like b
    t0 = utcnow()

    def learn(memory, look, at):
        with client.app.state.session_factory() as db:
            person = db.get(Person, red)
            face = _face(look)
            similarity = float(face.embedding @ _face(RED).embedding)
            return KioskLearning(db, faces, settings, memory).learn(person, face, similarity, at)

    memory = LearningMemory()
    a = learn(memory, look_a, t0)
    assert a is not None
    assert learn(memory, look_b, t0 + timedelta(minutes=30)) is None  # within the hour
    b = learn(memory, look_b, t0 + timedelta(minutes=61))
    c = learn(memory, look_c, t0 + timedelta(minutes=122))
    assert b is not None and c is not None

    with client.app.state.session_factory() as db:
        samples = db.get(Person, red).samples
        learned = [s.id for s in samples if s.source == "kiosk"]
        assert learned == [a.id, c.id]  # b, the one most like c, made room for it
        assert len([s for s in samples if s.source is None]) == 3
        assert db.get(FaceSample, b.id) is None
    assert len(faces.index) == 3 + 3 + 2  # registered photos, and a and c: b left the index

    # After a restart, the database remembers when the last sample was learned.
    restarted = LearningMemory()
    assert learn(restarted, look_b, t0 + timedelta(minutes=150)) is None
    assert learn(restarted, look_b, t0 + timedelta(minutes=190)) is not None


def test_by_default_it_learns_every_few_minutes_and_keeps_a_hundred():
    """The defaults: one sample a person every 5 minutes, up to 100 a person."""
    fields = Settings.model_fields
    assert fields["kiosk_learn_minutes"].default == 5
    assert fields["kiosk_learned_samples"].default == 100
    memory = LearningMemory()
    t0 = utcnow()
    assert memory.claim(1, t0, lambda: None, timedelta(minutes=5))
    assert not memory.claim(1, t0 + timedelta(minutes=4), lambda: None, timedelta(minutes=5))
    assert memory.claim(2, t0 + timedelta(minutes=4), lambda: None, timedelta(minutes=5))
    assert memory.claim(1, t0 + timedelta(minutes=5), lambda: None, timedelta(minutes=5))


def test_how_sure_a_match_must_be_to_learn_is_a_setting(admin_client):
    red = _person(admin_client, RED, "Amy Lin")
    _person(admin_client, GREEN, "Ben Wu")
    count = len(_samples(admin_client, red))
    settings = admin_client.app.state.settings
    assert Settings.model_fields["kiosk_learn_similarity"].default == 0.60

    settings.kiosk_learn_similarity = 0.9  # NEW_LOOK matches at 0.82: recognised, not learned
    assert scan(admin_client, NEW_LOOK).json()["status"] == "recognized"
    assert len(_samples(admin_client, red)) == count

    settings.kiosk_learn_similarity = 0.80  # lowered: the same frame is learned now
    scan(admin_client, NEW_LOOK)
    assert len(_samples(admin_client, red)) == count + 1
