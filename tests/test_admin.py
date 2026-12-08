from tests.conftest import ADMIN, BLUE, GREEN, RED, make_image, register, scan


def test_admin_requires_login(client):
    assert client.get("/api/admin/people").status_code == 401
    assert client.get("/api/auth/session").json()["authenticated"] is False


def test_login_logout(client):
    assert client.post("/api/auth/login", json={**ADMIN, "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json=ADMIN).status_code == 200
    session = client.get("/api/auth/session").json()
    assert session == {**session, "authenticated": True, "username": "admin", "role": "admin"}
    assert session["must_change_password"] is False
    client.post("/api/auth/logout")
    assert client.get("/api/admin/people").status_code == 401


def test_login_throttle(client):
    for _ in range(5):
        client.post("/api/auth/login", json={**ADMIN, "password": "nope"})
    assert client.post("/api/auth/login", json=ADMIN).status_code == 429


def test_create_list_update_delete_person(admin_client):
    files = [("images", ("a.png", make_image(RED), "image/png"))]
    data = {
        "full_name": "Linus",
        "person_type": "user",
        "job_title": "Kernel Dev",
        "status": "active",
    }
    created = admin_client.post("/api/admin/people", data=data, files=files)
    assert created.status_code == 201, created.text
    person = created.json()
    assert person["sample_count"] == 1 and len(person["samples"]) == 1

    listed = admin_client.get("/api/admin/people", params={"q": "kernel"}).json()
    assert [p["full_name"] for p in listed] == ["Linus"]
    assert admin_client.get("/api/admin/people", params={"type": "guest"}).json() == []

    updated = admin_client.patch(
        f"/api/admin/people/{person['id']}",
        json={"job_title": "Maintainer", "status": "disabled", "member_id": "L-1"},
    ).json()
    assert updated["job_title"] == "Maintainer" and updated["status"] == "disabled"

    # Disabled people are recognised but denied.
    access = scan(admin_client, RED).json()["access"]
    assert access["granted"] is False

    assert admin_client.delete(f"/api/admin/people/{person['id']}").status_code == 204
    assert admin_client.get(f"/api/admin/people/{person['id']}").status_code == 404
    assert scan(admin_client, RED).json()["status"] == "unknown"

    # The access log keeps the name snapshot after deletion.
    events = admin_client.get("/api/admin/events").json()
    assert events["total"] == 1 and events["items"][0]["person_name"] == "Linus"
    assert events["items"][0]["person_id"] is None


def test_update_rejects_null_name_and_unknown_fields(admin_client):
    person = register(admin_client, RED).json()["person"]
    url = f"/api/admin/people/{person['id']}"
    assert admin_client.patch(url, json={"full_name": None}).status_code == 422
    assert admin_client.patch(url, json={"bogus": 1}).status_code == 422


def test_valid_until_timezone_is_normalised(admin_client):
    person = register(admin_client, BLUE, person_type="guest").json()["person"]
    body = admin_client.patch(
        f"/api/admin/people/{person['id']}", json={"valid_until": "2030-01-01T10:00:00+02:00"}
    ).json()
    assert body["valid_until"] == "2030-01-01T08:00:00Z"


def test_samples_add_view_delete(admin_client):
    person = register(admin_client, RED).json()["person"]
    pid = person["id"]

    files = [("images", ("b.png", make_image((10, 10, 250)), "image/png"))]
    added = admin_client.post(f"/api/admin/people/{pid}/samples", files=files)
    assert added.status_code == 201
    sample_id = added.json()[0]["id"]

    image = admin_client.get(f"/api/admin/samples/{sample_id}/image")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"

    # A face that looks like someone else on file is refused, naming them...
    files = [("images", ("c.png", make_image(GREEN), "image/png"))]
    register(admin_client, GREEN, full_name="Other")
    refused = admin_client.post(f"/api/admin/people/{pid}/samples", files=files)
    assert refused.status_code == 409
    assert refused.json()["code"] == "face_registered"
    assert refused.json()["params"] == {"name": "Other"}
    # ...unless a mentor says it is this person: the kiosk keeps naming them wrongly, and
    # their own photos are what fixes it.
    files = [("images", ("c.png", make_image(GREEN), "image/png"))]
    anyway = admin_client.post(
        f"/api/admin/people/{pid}/samples", files=files, data={"anyway": "true"}
    )
    assert anyway.status_code == 201, anyway.text

    assert admin_client.delete(f"/api/admin/samples/{sample_id}").status_code == 204
    assert admin_client.get(f"/api/admin/people/{pid}").json()["sample_count"] == 4


def test_stats_events_and_maintenance(admin_client):
    register(admin_client, RED, full_name="User")
    guest = register(admin_client, BLUE, person_type="guest", full_name="Guest").json()["person"]
    scan(admin_client, RED)

    stats = admin_client.get("/api/admin/stats").json()
    assert stats == {
        **stats,
        "users": 1,
        "guests": 1,
        "inside": 1,
        "events_24h": 1,
        "granted_24h": 1,
    }

    filtered = admin_client.get("/api/admin/events", params={"direction": "out"}).json()
    assert filtered["total"] == 0

    admin_client.patch(
        f"/api/admin/people/{guest['id']}", json={"valid_until": "2000-01-01T00:00:00Z"}
    )
    purge = admin_client.post("/api/admin/maintenance/purge-expired-guests").json()
    assert purge["count"] == 1
    assert scan(admin_client, BLUE).json()["status"] == "unknown"

    assert admin_client.delete("/api/admin/events").json()["count"] == 1
    system = admin_client.get("/api/admin/system").json()
    assert system["indexed_people"] == 1 and system["engine"] == "Fake colour engine"

    reload = admin_client.post("/api/admin/maintenance/reload-index").json()
    assert reload["count"] == 3
