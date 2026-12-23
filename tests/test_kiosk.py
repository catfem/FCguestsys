from datetime import timedelta

from app.models import AccessEvent, Person, UnknownFace, utcnow
from tests.conftest import (
    BLACK,
    BLUE,
    GREEN,
    RED,
    LanClient,
    make_image,
    make_stripes,
    register,
    scan,
)


def test_config(client):
    body = client.get("/api/kiosk/config").json()
    assert body["team_number"] == "8806"
    assert body["location_name_zh"] == "崇光高中 · 機器人工作室"
    assert body["closing_time"] == "00:00"
    assert body["timezone"] == "Asia/Taipei"  # the pages show times in it
    assert body["registration_samples"] >= 1
    assert body["guest_pass_hours"] == 24


def test_detect_follows_faces_without_recording_anything(client):
    def detect(color):
        files = {"image": ("frame.png", make_image(color), "image/png")}
        return client.post("/api/kiosk/detect", files=files).json()

    assert detect(RED) == {
        "image_size": [160, 160],
        "faces": [{"box": [0, 0, 160, 160], "score": 0.99}],
        # what a scan needs, so the kiosk does not take a smaller face for one it found
        "min_face_size": client.app.state.settings.min_face_size,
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


def test_the_access_log_names_the_camera(admin_client):
    register(admin_client, RED, full_name="Ada")
    assert scan(admin_client, RED, mode="in", camera="  Front door ").status_code == 200
    _age_events(admin_client, seconds=60)
    scan(admin_client, RED, mode="out", camera="")  # blank: a kiosk with one unnamed camera
    events = admin_client.get("/api/admin/events").json()["items"]
    assert [(e["direction"], e["camera"]) for e in events] == [("out", None), ("in", "Front door")]
    too_long = scan(admin_client, RED, camera="x" * 41)
    assert too_long.status_code == 422


def test_entry_and_exit_cameras_that_both_see_someone_do_not_flip_them(client):
    """Someone standing where the entry camera and the exit camera both see them is signed in
    once, not in and out on every scan; once they have left, the exit camera signs them out."""
    register(client, RED, full_name="Ada")
    first = scan(client, RED, mode="in", camera="Way in").json()["access"]
    assert first["direction"] == "in" and not first["repeat"]
    for _ in range(3):
        exit_cam = scan(client, RED, mode="out", camera="Way out").json()["access"]
        assert exit_cam["direction"] == "in" and exit_cam["repeat"]
        entry_cam = scan(client, RED, mode="in", camera="Way in").json()["access"]
        assert entry_cam["direction"] == "in" and entry_cam["repeat"]

    _age_events(client, seconds=60)  # out of every camera's sight for a minute
    leaving = scan(client, RED, mode="out", camera="Way out").json()["access"]
    assert leaving["direction"] == "out" and not leaving["repeat"]
    with client.app.state.session_factory() as db:
        events = db.query(AccessEvent).order_by(AccessEvent.id).all()
        assert [(e.direction, e.camera) for e in events] == [("in", "Way in"), ("out", "Way out")]


def test_an_unregistered_face_is_logged_with_the_camera(client):
    scan(client, GREEN, capture=True, camera="Back door")
    with client.app.state.session_factory() as db:
        event = db.query(AccessEvent).one()
        assert (event.reason_code, event.camera) == ("unregistered", "Back door")


def test_two_auto_cameras_record_a_person_once(client):
    register(client, RED, full_name="Ada")
    assert scan(client, RED, camera="Door").json()["access"]["direction"] == "in"
    again = scan(client, RED, camera="Bench").json()["access"]
    assert again["direction"] == "in" and again["repeat"]


def test_kiosks_at_two_doors_share_who_is_in(client):
    """A kiosk at the front door and one at the back door are two screens of one server: someone
    can come in at either door and leave by the other."""
    back_door = LanClient(client.app, client=("192.168.1.51", 50000))
    register(client, RED, full_name="Ada")
    passages = [(client, "Front door", "in"), (back_door, "Back door", "out")]
    passages += [(back_door, "Back door", "in"), (client, "Front door", "out")]
    for kiosk, camera, direction in passages:
        access = scan(kiosk, RED, camera=camera).json()["access"]
        assert (access["direction"], access["repeat"]) == (direction, False)
        _age_events(client, seconds=60)  # walked off, through the workshop
    with client.app.state.session_factory() as db:
        events = db.query(AccessEvent).order_by(AccessEvent.id).all()
        assert [(e.direction, e.camera) for e in events] == [(d, c) for _, c, d in passages]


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


def _age_events(client, seconds: int, in_view: bool = False) -> None:
    """As if `seconds` passed: with nobody at the camera, or (`in_view`) with everyone who was
    there staying in front of it."""
    with client.app.state.session_factory() as db:
        for event in db.query(AccessEvent):
            event.created_at -= timedelta(seconds=seconds)
        db.commit()
    if not in_view:
        sightings = client.app.state.sightings
        for person_id, at in list(sightings._seen.items()):
            sightings._seen[person_id] = at - timedelta(seconds=seconds)


def test_approval_takes_effect_within_the_cooldown(client):
    client.app.state.settings.require_user_approval = True
    person = register(client, RED, full_name="Hanna").json()["person"]
    assert scan(client, RED).json()["access"]["code"] == "pending"

    with client.app.state.session_factory() as db:
        db.get(Person, person["id"]).status = "active"
        db.commit()

    access = scan(client, RED).json()["access"]
    assert access == {**access, "granted": True, "code": "ok", "direction": "in", "repeat": False}


# ---------------------------------------------------------------- several people at once


def _register_pair(client):
    ada = register(client, RED, full_name="Ada Lin", member_id="8806-S01").json()["person"]
    ben = register(client, GREEN, full_name="Ben Wu", member_id="8806-S02").json()["person"]
    return ada, ben


def test_scan_signs_in_everyone_in_the_frame(client):
    ada, ben = _register_pair(client)
    body = scan(client, make_stripes([(RED, 200), (GREEN, 160)])).json()

    assert [f["person"]["id"] for f in body["faces"]] == [ada["id"], ben["id"]]  # largest first
    for face in body["faces"]:
        assert face["status"] == "recognized"
        assert face["access"]["direction"] == "in" and not face["access"]["repeat"]
        assert face["hours"] is not None
    assert body["faces"][1]["face"]["box"] == [200, 0, 160, 160]
    # The top-level fields still describe the largest face, for older kiosk pages.
    assert body["person"]["id"] == ada["id"] and body["status"] == "recognized"
    assert body["site"]["students_inside"] == 2
    with client.app.state.session_factory() as db:
        assert db.query(AccessEvent).count() == 2
        assert {p.full_name for p in db.query(Person).filter(Person.is_inside)} == {
            "Ada Lin",
            "Ben Wu",
        }


def test_people_who_stay_in_view_are_not_signed_out(client):
    _ada, ben = _register_pair(client)
    group = make_stripes([(RED, 160), (GREEN, 160)])
    scan(client, group)

    # A minute later, both still at the camera: the scans only repeat the sign-in.
    _age_events(client, seconds=60, in_view=True)
    for face in scan(client, group).json()["faces"]:
        assert face["access"]["direction"] == "in" and face["access"]["repeat"]

    # Ben walked off a minute ago while Ada stayed. When he comes back he is signed out.
    _age_events(client, seconds=60, in_view=True)
    client.app.state.sightings._seen[ben["id"]] -= timedelta(seconds=60)
    faces = scan(client, group).json()["faces"]
    assert [f["access"]["direction"] for f in faces] == ["in", "out"]
    assert [f["access"]["repeat"] for f in faces] == [True, False]


def test_strangers_beside_a_member_are_each_saved_once(client):
    _register_pair(client)
    frame = make_stripes([(BLUE, 200), (RED, 160), ((40, 200, 200), 120)])
    body = scan(client, frame, capture=True).json()

    statuses = [f["status"] for f in body["faces"]]
    assert statuses == ["unknown", "recognized", "unknown"]
    # Each stranger gets their own saved face, so a group can register one after another.
    first, second = body["faces"][0]["capture"], body["faces"][2]["capture"]
    assert first["new"] is True and second["new"] is True
    assert first["token"] != second["token"]
    assert body["faces"][1]["access"]["granted"] is True
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 2

    # Seen again: the same two saved faces, nothing new.
    body = scan(client, frame, capture=True).json()
    again = [body["faces"][0]["capture"], body["faces"][2]["capture"]]
    assert [c["token"] for c in again] == [first["token"], second["token"]]
    assert not any(c["new"] for c in again)
    # Without `capture` (a passer-by who did not stop), nothing is saved.
    assert scan(client, frame).json()["faces"][0]["capture"] is None
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 2


def test_a_face_turned_away_is_not_saved_as_a_stranger(client):
    """Someone walking past, caught with their head turned: no photo saved, and the kiosk is
    told the face was not clear (it does not count toward offering registration)."""
    turned = (40, 200, 200)
    client.app.state.faces.engine.unclear.add(turned)
    frame = make_stripes([(BLUE, 200), (turned, 160)])
    faces = scan(client, frame, capture=True).json()["faces"]

    assert [f["status"] for f in faces] == ["unknown", "unknown"]
    assert [f["clear"] for f in faces] == [True, False]
    assert faces[0]["capture"]["new"] is True
    assert faces[1]["capture"] is None
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 1


def test_a_group_registers_from_their_saved_faces(client):
    frame = make_stripes([(BLUE, 200), ((40, 200, 200), 160)])
    faces = scan(client, frame, capture=True).json()["faces"]
    tokens = [f["capture"]["token"] for f in faces]

    for name, token in zip(["Chen Yu", "Lin Mei"], tokens, strict=True):
        response = client.post(
            "/api/kiosk/register",
            data={
                "full_name": name,
                "person_type": "guest",
                "role": "visiting_team",
                "department": "Team 9999",
                "capture_token": token,
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["access"]["granted"] is True

    _age_events(client, seconds=60)
    faces = scan(client, frame).json()["faces"]
    assert [f["person"]["full_name"] for f in faces] == ["Chen Yu", "Lin Mei"]
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 0


def test_limits_on_faces(client):
    _register_pair(client)
    # Too small (far away) to be reliable: ignored.
    assert len(scan(client, make_stripes([(RED, 160), (GREEN, 40)])).json()["faces"]) == 1

    # The same person twice (a photo held up beside them) counts once.
    body = scan(client, make_stripes([(RED, 160), (BLACK, 20), (RED, 100)])).json()
    assert len(body["faces"]) == 1 and body["faces"][0]["face"]["box"][0] == 0

    client.app.state.settings.kiosk_max_faces = 1
    _age_events(client, seconds=60)
    body = scan(client, make_stripes([(GREEN, 120), (RED, 160)])).json()
    assert [f["person"]["full_name"] for f in body["faces"]] == ["Ada Lin"]  # the largest
    with client.app.state.session_factory() as db:
        assert db.query(AccessEvent).filter(AccessEvent.person_name == "Ben Wu").count() == 0


def test_detect_reports_every_face(client):
    files = {"image": ("f.png", make_stripes([(RED, 100), (GREEN, 160)]), "image/png")}
    faces = client.post("/api/kiosk/detect", files=files).json()["faces"]
    assert [f["box"] for f in faces] == [[100, 0, 160, 160], [0, 0, 100, 160]]
