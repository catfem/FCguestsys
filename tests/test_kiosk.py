from datetime import timedelta

from app.models import AccessEvent, Person, utcnow
from tests.conftest import BLACK, BLUE, GREEN, RED, make_image, register, scan


def test_config(client):
    body = client.get("/api/kiosk/config").json()
    assert body["team_number"] == "8806"
    assert body["location_name_zh"] == "崇光高中 · 機器人工作室"
    assert body["closing_time"] == "21:00"
    assert body["registration_samples"] >= 1
    assert body["guest_pass_hours"] == 24


def test_detect_follows_faces_without_recording_anything(client):
    def detect(color):
        files = {"image": ("frame.png", make_image(color), "image/png")}
        return client.post("/api/kiosk/detect", files=files).json()

    assert detect(RED) == {
        "image_size": [160, 160],
        "faces": [{"box": [0, 0, 160, 160], "score": 0.99}],
    }
    assert detect(BLACK)["faces"] == []
    with client.app.state.session_factory() as db:
        assert db.query(AccessEvent).count() == 0  # unlike /scan, nothing is logged
    bad = client.post("/api/kiosk/detect", files={"image": ("x.jpg", b"nope", "image/jpeg")})
    assert bad.status_code == 422  # same as /scan for a corrupt image


def test_no_face_and_unknown(client):
    assert scan(client, BLACK).json()["status"] == "no_face"
    body = scan(client, RED).json()
    assert body["status"] == "unknown"
    assert body["face"]["box"] == [0, 0, 160, 160]


def test_register_user_then_recognized_and_checked_in(client):
    response = register(
        client, RED, full_name="Ada Lovelace", job_title="Engineer", member_id="E-42"
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["samples_saved"] == 3
    assert body["person"]["member_id"] == "E-42"
    assert body["person"]["valid_until"] is None

    result = scan(client, RED).json()
    assert result["status"] == "recognized"
    assert result["person"]["full_name"] == "Ada Lovelace"
    assert result["person"]["job_title"] == "Engineer"
    assert result["access"] == {
        **result["access"],
        "granted": True,
        "direction": "in",
        "repeat": False,
    }
    assert result["person"]["is_inside"] is True

    # A different face is still unknown.
    assert scan(client, GREEN).json()["status"] == "unknown"


def test_guest_gets_generated_id_and_pass(client):
    body = register(client, GREEN, person_type="guest", full_name="Grace", host_name="Ada").json()
    person = body["person"]
    assert person["person_type"] == "guest"
    assert person["member_id"].startswith("G-")
    assert person["valid_until"].endswith("Z")
    assert person["host_name"] == "Ada"


def test_duplicate_face_is_rejected(client):
    assert register(client, RED, full_name="First").status_code == 201
    response = register(client, RED, full_name="Second")
    assert response.status_code == 409
    assert "First" in response.json()["detail"]


def test_duplicate_member_id_is_rejected(client):
    assert register(client, RED, member_id="X1").status_code == 201
    assert register(client, GREEN, member_id="X1").status_code == 409


def test_registration_requires_a_face(client):
    response = register(client, BLACK, full_name="Nobody")
    assert response.status_code == 422
    assert "face" in response.json()["detail"].lower()


def test_registration_validates_name(client):
    assert register(client, RED, full_name="   ").status_code == 422


def test_cooldown_repeats_decision_then_auto_toggles(client):
    register(client, RED, full_name="Ada")
    first = scan(client, RED).json()["access"]
    again = scan(client, RED).json()["access"]
    assert first["direction"] == "in" and not first["repeat"]
    assert again["direction"] == "in" and again["repeat"]

    _age_events(client, seconds=60)
    leaving = scan(client, RED).json()
    assert leaving["access"]["direction"] == "out"
    assert leaving["person"]["is_inside"] is False


def test_explicit_direction_bypasses_cooldown_for_other_direction(client):
    register(client, RED, full_name="Ada")
    assert scan(client, RED, mode="in").json()["access"]["direction"] == "in"
    out = scan(client, RED, mode="out").json()["access"]
    assert out["direction"] == "out" and not out["repeat"]


def test_expired_guest_is_denied(client):
    register(client, BLUE, person_type="guest", full_name="Old Guest")
    with client.app.state.session_factory() as db:
        guest = db.query(Person).one()
        guest.valid_until = utcnow() - timedelta(hours=1)
        db.commit()
    access = scan(client, BLUE).json()["access"]
    assert access["granted"] is False
    assert access["code"] == "expired"
    assert "expired" in access["reason"]

    # Repeats within the cooldown keep the denial code.
    assert scan(client, BLUE).json()["access"]["code"] == "expired"


def test_pending_user_when_approval_required(client):
    client.app.state.settings.require_user_approval = True
    body = register(client, RED, full_name="Newbie").json()
    assert body["person"]["status"] == "pending"
    access = scan(client, RED).json()["access"]
    assert access["granted"] is False
    assert access["code"] == "pending"
    assert "approval" in access["reason"]


def test_invalid_image_upload(client):
    files = {"image": ("x.png", b"not an image", "image/png")}
    response = client.post("/api/kiosk/scan", files=files)
    assert response.status_code == 422


def test_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]


def _age_events(client, seconds: int) -> None:
    with client.app.state.session_factory() as db:
        for event in db.query(AccessEvent):
            event.created_at -= timedelta(seconds=seconds)
        db.commit()


def test_approval_takes_effect_within_the_cooldown(client):
    client.app.state.settings.require_user_approval = True
    person = register(client, RED, full_name="Hanna").json()["person"]
    assert scan(client, RED).json()["access"]["code"] == "pending"

    with client.app.state.session_factory() as db:
        db.get(Person, person["id"]).status = "active"
        db.commit()

    access = scan(client, RED).json()["access"]
    assert access == {**access, "granted": True, "code": "ok", "direction": "in", "repeat": False}
