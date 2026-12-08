"""Fewer wrong names: two scans must agree, look-alikes need a clearer match, and admins see the
face behind each sign-in, the close calls, and can mark a wrong name."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.main import create_app
from app.models import AccessEvent, AccessPhoto, FaceSample, Person, utcnow
from app.services.access import CONFIRM_WINDOW, Sightings
from app.services.corrections import purge_photos
from tests.conftest import ADMIN, GREEN, RED, FakeEngine, LanClient, register, scan

AMY = RED
# Cosine 0.85 with RED: under the test threshold (0.9), so registering Bo is not refused as
# Amy's face, but within LOOKALIKE_BELOW of it, so the two are look-alikes.
BO_LIKE_AMY = (0, 160, 255)
# 0.94 like Amy (over the threshold, clearly ahead of Bo at 0.80) but not 0.95 (threshold +
# LOOKALIKE_EXTRA): named Amy while she has no look-alike, unsure once Bo is registered.
NEAR_AMY = (90, 0, 255)


def app_client(settings, **changes):
    return LanClient(create_app(settings.model_copy(update=changes), FakeEngine()))


def admin_login(client):
    assert client.post("/api/auth/login", json=ADMIN).status_code == 200


def db_session(client):
    return client.app.state.session_factory()


# ----------------------------------------------------------------- two scans must agree
def test_agreement_counts_separate_scans_within_the_window():
    sightings = Sightings()
    now = utcnow()
    assert sightings.agree(1, now, needed=1)
    assert not sightings.agree(2, now, needed=2)
    assert sightings.agree(2, now + timedelta(milliseconds=50), needed=2)
    # Too far apart: the first scan no longer counts.
    assert not sightings.agree(3, now, needed=2)
    assert not sightings.agree(3, now + CONFIRM_WINDOW + timedelta(seconds=1), needed=2)
    assert sightings.agree(3, now + CONFIRM_WINDOW + timedelta(seconds=1.2), needed=2)
    # Each person counts on their own.
    assert not sightings.agree(4, now, needed=2)
    assert not sightings.agree(5, now, needed=2)


def test_a_new_arrival_is_recorded_once_two_scans_agree(settings):
    with app_client(settings, kiosk_confirm_scans=2) as client:
        assert register(client, AMY, full_name="Amy").status_code == 201
        first = scan(client, AMY, mode="out").json()
        assert first["faces"][0]["status"] == "checking"
        assert first["faces"][0]["person"] is None
        second = scan(client, AMY, mode="out").json()
        assert second["status"] == "recognized"
        assert second["access"]["direction"] == "out"
        # While she stays in view, scans repeat that without waiting again.
        third = scan(client, AMY, mode="out").json()
        assert third["status"] == "recognized" and third["access"]["repeat"] is True
        with db_session(client) as db:
            kiosk = db.scalars(select(AccessEvent).where(AccessEvent.source == "kiosk")).all()
            assert [e.direction.value for e in kiosk] == ["out"]


# ----------------------------------------------------------------- look-alikes
def test_look_alikes_need_a_clearer_match(client):
    assert register(client, AMY, full_name="Amy").status_code == 201
    assert scan(client, NEAR_AMY).json()["faces"][0]["status"] == "recognized"

    assert register(client, BO_LIKE_AMY, full_name="Bo").status_code == 201
    faces = client.app.state.faces
    with db_session(client) as db:
        amy = db.scalar(select(Person).where(Person.full_name == "Amy"))
        bo = db.scalar(select(Person).where(Person.full_name == "Bo"))
    assert faces.is_lookalike(amy.id) and faces.is_lookalike(bo.id)
    # The same face is not clear enough now that someone looks like Amy...
    assert scan(client, NEAR_AMY).json()["faces"][0]["status"] == "unsure"
    # ...but Amy herself still is, and Bo too.
    assert scan(client, AMY).json()["faces"][0]["person"]["full_name"] == "Amy"
    assert scan(client, BO_LIKE_AMY).json()["faces"][0]["person"]["full_name"] == "Bo"


def test_someone_unlike_everyone_is_not_a_look_alike(client):
    register(client, AMY, full_name="Amy")
    register(client, GREEN, full_name="Gil")
    faces = client.app.state.faces
    with db_session(client) as db:
        ids = db.scalars(select(Person.id)).all()
    assert not any(faces.is_lookalike(person_id) for person_id in ids)


# ----------------------------------------------------------------- the log: photo, runner-up
def test_each_kiosk_name_keeps_its_face_and_who_came_second(admin_client):
    register(admin_client, AMY, full_name="Amy")
    register(admin_client, BO_LIKE_AMY, full_name="Bo")
    assert scan(admin_client, AMY, mode="out").json()["access"]["granted"] is True

    page = admin_client.get("/api/admin/events").json()
    kiosk = [e for e in page["items"] if e["source"] == "kiosk"]
    assert len(kiosk) == 1
    event = kiosk[0]
    assert event["person_name"] == "Amy" and event["has_photo"] is True
    assert event["runner_up_name"] == "Bo"
    assert event["runner_up_similarity"] == pytest.approx(0.847, abs=0.01)
    photo = admin_client.get(f"/api/admin/events/{event['id']}/photo")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"

    # 1.00 against 0.85: a close call (less than 0.10 ahead? no, 0.15) is not listed...
    close = admin_client.get("/api/admin/events", params={"close": "true"}).json()
    assert close["total"] == 0
    # ...a match only 0.07 ahead would be.
    with db_session(admin_client) as db:
        row = db.get(AccessEvent, event["id"])
        row.runner_up_similarity = 0.93
        db.commit()
    close = admin_client.get("/api/admin/events", params={"close": "true"}).json()
    assert [e["id"] for e in close["items"]] == [event["id"]]


def test_no_photos_are_kept_when_turned_off(settings):
    with app_client(settings, access_photo_days=0) as client:
        admin_login(client)
        register(client, AMY, full_name="Amy")
        scan(client, AMY, mode="out")
        events = client.get("/api/admin/events").json()["items"]
        assert not any(e["has_photo"] for e in events)


def test_old_photos_and_a_deleted_persons_photos_go(admin_client, settings):
    amy = register(admin_client, AMY, full_name="Amy").json()["person"]
    register(admin_client, GREEN, full_name="Gil")
    scan(admin_client, AMY, mode="out")
    scan(admin_client, GREEN, mode="out")
    with db_session(admin_client) as db:
        assert len(db.scalars(select(AccessPhoto)).all()) == 2
        later = utcnow() + timedelta(days=settings.access_photo_days + 1)
        assert purge_photos(db, settings, now=utcnow()) == 0
        assert purge_photos(db, settings, now=later) == 2

    scan(admin_client, GREEN, mode="in")
    scan(admin_client, AMY, mode="in")
    assert admin_client.delete(f"/api/admin/people/{amy['id']}").status_code == 204
    with db_session(admin_client) as db:
        photos = db.scalars(select(AccessPhoto)).all()
        owners = {db.get(AccessEvent, p.event_id).person_name for p in photos}
        assert owners == {"Gil"}


# ----------------------------------------------------------------- "not him/her"
def test_marking_a_wrong_name_undoes_it(admin_client):
    amy = register(admin_client, AMY, full_name="Amy").json()["person"]
    gil = register(admin_client, GREEN, full_name="Gil").json()["person"]
    assert scan(admin_client, AMY).json()["access"]["direction"] == "in"
    out = scan(admin_client, AMY, mode="out").json()
    assert out["access"]["direction"] == "out"
    assert admin_client.get(f"/api/admin/people/{amy['id']}").json()["is_inside"] is False
    event = admin_client.get("/api/admin/events").json()["items"][0]  # the newest: the exit
    assert event["direction"] == "out"

    marked = admin_client.post(f"/api/admin/events/{event['id']}/wrong-person")
    assert marked.status_code == 200, marked.text
    body = marked.json()
    assert body["granted"] is False and body["reason_code"] == "wrong_person"
    assert body["mistaken_id"] == amy["id"] and body["mistaken_name"] == "Amy"
    assert body["person_id"] is None and body["person_name"].startswith("Unregistered #")
    assert body["corrected_by"] and body["has_photo"] is True
    # Amy is in again (the wrong exit no longer counts), and the face waits as unregistered.
    assert admin_client.get(f"/api/admin/people/{amy['id']}").json()["is_inside"] is True
    captures = admin_client.get("/api/admin/captures").json()
    assert len(captures) == 1
    # Once only.
    again = admin_client.post(f"/api/admin/events/{event['id']}/wrong-person")
    assert again.status_code == 422 and again.json()["code"] == "not_a_kiosk_name"

    # Saying who it really was moves the entry to them.
    assigned = admin_client.post(
        f"/api/admin/captures/{captures[0]['id']}/assign",
        json={"person_id": gil["id"], "anyway": True},
    )
    assert assigned.status_code == 200, assigned.text
    with db_session(admin_client) as db:
        row = db.get(AccessEvent, event["id"])
        assert (row.person_id, row.person_name, row.mistaken_name) == (gil["id"], "Gil", "Amy")

    accuracy = admin_client.get("/api/admin/events/accuracy").json()
    assert accuracy["named"] == 2 and accuracy["wrong"] == 1 and accuracy["close"] == 1


def test_the_face_learned_from_a_wrong_name_is_forgotten(settings):
    # A lower threshold so a face only 0.71 like Amy is named and worth learning.
    with app_client(settings, match_threshold=0.6) as client:
        admin_login(client)
        amy = register(client, AMY, full_name="Amy").json()["person"]
        yellow = (0, 255, 255)
        result = scan(client, yellow, mode="out").json()
        assert result["person"]["full_name"] == "Amy"
        with db_session(client) as db:
            learned = db.scalars(select(FaceSample).where(FaceSample.source == "kiosk")).all()
            assert len(learned) == 1 and learned[0].access_event_id is not None
            event_id = learned[0].access_event_id
        indexed = len(client.app.state.faces.index)
        assert client.post(f"/api/admin/events/{event_id}/wrong-person").status_code == 200
        with db_session(client) as db:
            assert not db.scalars(select(FaceSample).where(FaceSample.source == "kiosk")).all()
            assert len(db.get(Person, amy["id"]).samples) == 3
        assert len(client.app.state.faces.index) == indexed - 1


def test_only_admins_mark_wrong_names_and_only_kiosk_names(admin_client):
    amy = register(admin_client, AMY, full_name="Amy").json()["person"]
    scan(admin_client, AMY, mode="out")
    admin_client.patch(f"/api/admin/people/{amy['id']}", json={"is_inside": True})
    events = admin_client.get("/api/admin/events").json()["items"]
    kiosk = next(e for e in events if e["source"] == "kiosk")
    by_hand = next(e for e in events if e["source"] == "admin")
    refused = admin_client.post(f"/api/admin/events/{by_hand['id']}/wrong-person")
    assert refused.status_code == 422 and refused.json()["code"] == "not_a_kiosk_name"
    missing = admin_client.post("/api/admin/events/9999/wrong-person")
    assert missing.status_code == 404 and missing.json()["code"] == "access_event_not_found"

    created = admin_client.post(
        "/api/admin/accounts",
        json={"username": "coach", "display_name": "Coach", "role": "mentor"},
    ).json()
    admin_client.post("/api/auth/logout")
    assert (
        admin_client.post(
            "/api/auth/login",
            json={"username": "coach", "password": created["temporary_password"]},
        ).status_code
        == 200
    )
    admin_client.post(
        "/api/auth/password",
        json={
            "current_password": created["temporary_password"],
            "new_password": "coach-long-password-1",
        },
    )
    mentor = admin_client.post(f"/api/admin/events/{kiosk['id']}/wrong-person")
    assert mentor.status_code == 403 and mentor.json()["code"] == "admin_only"
    # Mentors still see the face.
    assert admin_client.get(f"/api/admin/events/{kiosk['id']}/photo").status_code == 200
