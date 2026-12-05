"""Paired kiosk screens keep their cameras on the server, set at the kiosk or in the admin panel."""

from app.models import AccessEvent, KioskCamera
from tests.conftest import ADMIN, RED, LanClient, register, scan


def _pair(app, name: str, address: str) -> LanClient:
    """A browser at `address` that an admin paired as the kiosk screen `name`."""
    screen = LanClient(app, client=(address, 50000))
    screen.post("/api/auth/login", json=ADMIN)
    assert screen.post("/api/admin/kiosk-devices", json={"name": name}).status_code == 201
    screen.post("/api/auth/logout")  # a kiosk runs without anyone signed in
    return screen


def _report(screen, webcams, using=()):
    body = {
        "webcams": [{"key": key, "label": label} for key, label in webcams],
        "using": [
            {"key": key, "label": label, "name": name, "mode": mode}
            for key, label, name, mode in using
        ],
    }
    answer = screen.post("/api/kiosk/cameras/report", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _used(screen_body):
    return [(c["key"], c["name"], c["mode"]) for c in screen_body["cameras"] if c["used"]]


def test_each_paired_screen_keeps_its_own_cameras(client):
    front = _pair(client.app, "Front door", "192.168.1.61")
    back = _pair(client.app, "Back door", "192.168.1.62")

    # Each screen reports its webcams; the one it is using becomes its choice.
    body = _report(
        front, [("f1", "Desk cam"), ("f2", "USB cam")], [("f1", "Desk cam", None, "kiosk")]
    )
    assert body["managed"] is True and body["device"] == "Front door"
    assert _used(body) == [("f1", None, "kiosk")]
    _report(back, [("b1", "USB cam")], [("b1", "USB cam", "Way out", "out")])

    assert _used(front.get("/api/kiosk/cameras").json()) == [("f1", None, "kiosk")]
    assert _used(back.get("/api/kiosk/cameras").json()) == [("b1", "Way out", "out")]

    # Reporting again changes nothing that was set up.
    _report(front, [("f1", "Desk cam"), ("f2", "USB cam")], [("f2", "USB cam", "x", "in")])
    assert _used(front.get("/api/kiosk/cameras").json()) == [("f1", None, "kiosk")]

    client.post("/api/auth/login", json=ADMIN)
    screens = {d["name"]: d for d in client.get("/api/admin/kiosk-devices").json()}
    assert [c["key"] for c in screens["Front door"]["cameras"]] == ["f1", "f2"]
    assert [c["label"] for c in screens["Back door"]["cameras"]] == ["USB cam"]


def test_a_paired_screen_logs_its_name_when_the_camera_has_none(client):
    front = _pair(client.app, "Front door", "192.168.1.61")
    register(client, RED, full_name="Ada")
    assert scan(front, RED).json()["access"]["direction"] == "in"
    with client.app.state.session_factory() as db:
        assert db.query(AccessEvent).one().camera == "Front door"


def test_the_kiosk_chooses_its_cameras(client):
    front = _pair(client.app, "Front door", "192.168.1.61")
    _report(front, [("f1", "Desk cam"), ("f2", "USB cam")], [("f1", "Desk cam", None, "kiosk")])

    choice = [
        {"key": "f1", "label": "Desk cam", "name": "Way in ", "mode": "in", "used": True},
        {"key": "f2", "label": "USB cam", "name": "Way out", "mode": "out", "used": True},
    ]
    body = front.put("/api/kiosk/cameras", json={"cameras": choice}).json()
    assert _used(body) == [("f1", "Way in", "in"), ("f2", "Way out", "out")]

    none = [{**camera, "used": False} for camera in choice]
    refused = front.put("/api/kiosk/cameras", json={"cameras": none})
    assert refused.status_code == 422 and refused.json()["code"] == "camera_needed"
    five = [{"key": f"c{i}", "label": f"Cam {i}", "used": True} for i in range(5)]
    refused = front.put("/api/kiosk/cameras", json={"cameras": five})
    assert refused.status_code == 422 and refused.json()["code"] == "too_many_cameras"
    assert refused.json()["params"] == {"max": 4}


def test_an_admin_sets_up_a_screens_cameras(client):
    front = _pair(client.app, "Front door", "192.168.1.61")
    back = _pair(client.app, "Back door", "192.168.1.62")
    cameras = _report(
        front, [("f1", "Desk cam"), ("f2", "USB cam")], [("f1", "Desk cam", None, "kiosk")]
    )["cameras"]
    back_camera = _report(back, [("b1", "USB cam")], [("b1", "USB cam", None, "kiosk")])["cameras"][
        0
    ]
    first, second = (c["id"] for c in cameras)

    client.post("/api/auth/login", json=ADMIN)
    changes = [
        {"id": first, "used": False, "name": None, "mode": "kiosk"},
        {"id": second, "used": True, "name": "Hallway", "mode": "in"},
    ]
    front_id = next(
        d["id"] for d in client.get("/api/admin/kiosk-devices").json() if d["name"] == "Front door"
    )
    answer = client.patch(
        f"/api/admin/kiosk-devices/{front_id}", json={"name": "Main door", "cameras": changes}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["name"] == "Main door"
    # The screen sees the change the next time it asks.
    seen = front.get("/api/kiosk/cameras").json()
    assert seen["device"] == "Main door" and _used(seen) == [("f2", "Hallway", "in")]

    other = [{"id": back_camera["id"], "used": True, "name": None, "mode": "kiosk"}]
    refused = client.patch(f"/api/admin/kiosk-devices/{front_id}", json={"cameras": other})
    assert refused.status_code == 404 and refused.json()["code"] == "camera_not_found"
    off = [{**change, "used": False} for change in changes]
    refused = client.patch(f"/api/admin/kiosk-devices/{front_id}", json={"cameras": off})
    assert refused.status_code == 422 and refused.json()["code"] == "camera_needed"


def test_a_viewer_cannot_change_a_screen(client):
    _pair(client.app, "Front door", "192.168.1.61")
    client.post("/api/auth/login", json=ADMIN)
    body = client.post(
        "/api/admin/accounts",
        json={"username": "parent-rep", "display_name": "P", "role": "viewer"},
    ).json()
    viewer = LanClient(client.app, client=("192.168.1.70", 50000))
    viewer.post(
        "/api/auth/login", json={"username": "parent-rep", "password": body["temporary_password"]}
    )
    viewer.post(
        "/api/auth/password",
        json={"current_password": body["temporary_password"], "new_password": "viewing only 123"},
    )
    assert viewer.get("/api/admin/kiosk-devices").status_code == 200
    denied = viewer.patch("/api/admin/kiosk-devices/1", json={"name": "Mine"})
    assert denied.status_code == 403 and denied.json()["code"] == "view_only"


def test_an_unpaired_kiosk_keeps_its_cameras_in_its_browser(client):
    assert client.get("/api/kiosk/cameras").json() == {
        "managed": False,
        "device": None,
        "cameras": [],
    }
    assert _report(client, [("x", "Cam")], [("x", "Cam", None, "kiosk")])["managed"] is False
    choice = {"cameras": [{"key": "x", "label": "Cam", "used": True}]}
    refused = client.put("/api/kiosk/cameras", json=choice)
    assert refused.status_code == 403 and refused.json()["code"] == "kiosk_not_paired"
    with client.app.state.session_factory() as db:
        assert db.query(KioskCamera).count() == 0


def test_a_webcam_with_a_new_id_keeps_its_setup(client):
    """Browsers give webcams new ids when their site data is cleared: the name still matches."""
    front = _pair(client.app, "Front door", "192.168.1.61")
    _report(front, [("old-id", "Desk cam")], [("old-id", "Desk cam", "Way in", "in")])
    body = _report(front, [("new-id", "Desk cam")])
    assert [(c["key"], c["name"], c["used"]) for c in body["cameras"]] == [
        ("new-id", "Way in", True)
    ]


def test_removing_a_screen_removes_its_cameras(client):
    front = _pair(client.app, "Front door", "192.168.1.61")
    _report(front, [("f1", "Desk cam")], [("f1", "Desk cam", None, "kiosk")])
    client.post("/api/auth/login", json=ADMIN)
    assert client.delete("/api/admin/kiosk-devices/1").status_code == 204
    with client.app.state.session_factory() as db:
        assert db.query(KioskCamera).count() == 0
    assert front.get("/api/kiosk/cameras").json()["managed"] is False
