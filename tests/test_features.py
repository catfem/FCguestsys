"""Unregistered faces saved at the kiosk, presence and late nights, calendar and points."""

from datetime import date, datetime, timedelta

from app.models import AccessEvent, Direction, LateNight, Person, PointAdjustment, UnknownFace
from app.services.captures import CaptureService
from app.services.ledger import Points, TeamCalendar
from app.services.presence import Presence
from tests.conftest import BLUE, GREEN, RED, make_image, register, scan

TPE = timedelta(hours=8)


def utc(local: str) -> datetime:
    return datetime.fromisoformat(local) - TPE


def scan_capturing(client, color):
    files = {"image": ("frame.png", make_image(color), "image/png")}
    return client.post("/api/kiosk/scan", data={"capture": "true"}, files=files).json()


def _event(person, direction, at, **extra):
    return AccessEvent(
        person_id=person.id,
        person_name=person.full_name,
        person_type=person.person_type,
        direction=direction,
        granted=True,
        created_at=at,
        **extra,
    )


# --------------------------------------------------------- unregistered faces
def test_unknown_face_is_saved_once_and_registered_from_the_photo(client):
    first = scan_capturing(client, RED)
    assert first["status"] == "unknown"
    capture = first["capture"]
    assert capture["new"] is True and capture["samples"] == 1 and capture["sightings"] == 1

    again = scan_capturing(client, RED)["capture"]
    assert again["token"] == capture["token"] and again["new"] is False
    assert again["sightings"] == 2 and again["samples"] == 1  # same face: nothing new stored

    assert scan(client, GREEN).json()["capture"] is None  # without the flag nothing is saved
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 1
        assert db.query(AccessEvent).filter_by(reason_code="unregistered").count() == 2

    photo = client.get(f"/api/kiosk/captures/{capture['token']}/photo")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"

    data = {"full_name": "Kai", "person_type": "guest", "capture_token": capture["token"]}
    body = client.post("/api/kiosk/register", data=data).json()
    assert body["samples_saved"] == 1 and body["access"]["granted"] is True
    assert body["person"]["is_inside"] is True  # registering at the door signs them in

    # Now recognised; within the grace period a scan does not sign them back out.
    result = scan(client, RED).json()
    assert result["status"] == "recognized" and result["person"]["full_name"] == "Kai"
    assert result["access"]["direction"] == "in" and result["access"]["repeat"] is True
    with client.app.state.session_factory() as db:
        assert db.query(UnknownFace).count() == 0
        relinked = db.query(AccessEvent).filter_by(reason_code="unregistered").all()
        assert {e.person_name for e in relinked} == {"Kai"}
        assert all(e.person_id == body["person"]["id"] for e in relinked)

    gone = client.post("/api/kiosk/register", data=data)
    assert gone.status_code == 404 and gone.json()["code"] == "capture_not_found"


def test_saved_face_cannot_be_registered_twice(client):
    token = scan_capturing(client, RED)["capture"]["token"]
    register(client, RED, full_name="Already here")  # registered with new photos meanwhile
    data = {"full_name": "Copy", "person_type": "guest", "capture_token": token}
    response = client.post("/api/kiosk/register", data=data)
    assert response.status_code == 409 and response.json()["code"] == "face_registered"


def test_admin_lists_registers_and_deletes_unregistered_faces(admin_client):
    scan_capturing(admin_client, RED)
    scan_capturing(admin_client, GREEN)
    faces = admin_client.get("/api/admin/captures").json()
    assert len(faces) == 2 and faces[0]["sightings"] == 1
    assert admin_client.get(f"/api/admin/captures/{faces[0]['id']}/photo").status_code == 200

    created = admin_client.post(
        f"/api/admin/captures/{faces[0]['id']}/register",
        data={"full_name": "Mei", "person_type": "user", "role": "student"},
    ).json()
    assert created["full_name"] == "Mei" and created["member_id"] == "8806-S01"
    assert created["is_inside"] is False  # registered from the panel: not at the door

    assert admin_client.delete(f"/api/admin/captures/{faces[1]['id']}").status_code == 204
    assert admin_client.get("/api/admin/captures").json() == []


def test_a_missed_face_is_assigned_to_who_it_really_is(admin_client):
    """The kiosk did not know Kai from a new angle: an admin says who it is, and Kai's
    samples grow, so the kiosk knows that angle next time."""
    kai = register(admin_client, RED, full_name="Kai").json()["person"]
    angle = (0, 150, 255)  # close to Kai's face, below the match threshold
    scan_capturing(admin_client, angle)
    scan_capturing(admin_client, GREEN)  # a stranger: nobody it looks like
    faces = admin_client.get("/api/admin/captures").json()
    missed, stranger = sorted(faces, key=lambda f: f["suggestion"] is None)
    assert missed["suggestion"]["person_id"] == kai["id"]
    assert missed["suggestion"]["full_name"] == "Kai"
    assert 0.75 <= missed["suggestion"]["similarity"] < 0.9
    assert stranger["suggestion"] is None
    assert scan(admin_client, angle).json()["status"] != "recognized"

    before = len(admin_client.get(f"/api/admin/people/{kai['id']}").json()["samples"])
    person = admin_client.post(
        f"/api/admin/captures/{missed['id']}/assign", json={"person_id": kai["id"]}
    ).json()
    assert person["full_name"] == "Kai" and len(person["samples"]) == before + 1
    assert [f["id"] for f in admin_client.get("/api/admin/captures").json()] == [stranger["id"]]
    with admin_client.app.state.session_factory() as db:
        moved = db.query(AccessEvent).filter_by(reason_code="unregistered", person_id=kai["id"])
        assert moved.count() >= 1 and {e.person_name for e in moved} == {"Kai"}

    recognized = scan(admin_client, angle).json()
    assert recognized["status"] == "recognized" and recognized["person"]["id"] == kai["id"]

    gone = admin_client.post(
        f"/api/admin/captures/{missed['id']}/assign", json={"person_id": kai["id"]}
    )
    assert gone.status_code == 404 and gone.json()["code"] == "capture_not_found"


def test_a_saved_face_is_not_assigned_to_the_wrong_person(admin_client):
    kai = register(admin_client, RED, full_name="Kai").json()["person"]
    scan_capturing(admin_client, GREEN)
    [face] = admin_client.get("/api/admin/captures").json()
    register(admin_client, GREEN, full_name="Lee")  # registered with new photos meanwhile
    wrong = admin_client.post(
        f"/api/admin/captures/{face['id']}/assign", json={"person_id": kai["id"]}
    )
    assert wrong.status_code == 409 and wrong.json()["params"]["name"] == "Lee"
    missing = admin_client.post(f"/api/admin/captures/{face['id']}/assign", json={"person_id": 999})
    assert missing.status_code == 404 and missing.json()["code"] == "person_not_found"
    assert len(admin_client.get("/api/admin/captures").json()) == 1  # nothing changed


def test_unregistered_faces_expire(client):
    scan_capturing(client, RED)
    with client.app.state.session_factory() as db:
        face = db.query(UnknownFace).one()
        face.last_seen_at -= timedelta(days=31)
        db.commit()
        service = CaptureService(db, client.app.state.faces, client.app.state.settings)
        assert service.purge() == 1
    # Forgotten by the index too: the same face is saved as new again.
    assert scan_capturing(client, RED)["capture"]["new"] is True


# ------------------------------------------------------------------ presence
def test_late_night_is_noted_once_and_reported(admin_client):
    register(admin_client, RED, full_name="Night owl")
    settings = admin_client.app.state.settings
    with admin_client.app.state.session_factory() as db:
        person = db.query(Person).one()
        db.add(_event(person, Direction.IN, utc("2026-12-01 20:00")))
        person.is_inside = True
        db.commit()

        presence = Presence(db, settings)
        assert presence.note_late_nights(utc("2026-12-01 23:59")) == []
        assert presence.note_late_nights(utc("2026-12-02 00:01")) == ["Night owl"]
        assert presence.note_late_nights(utc("2026-12-02 00:30")) == []  # once per night
        row = db.query(LateNight).one()
        assert row.night == date(2026, 12, 1) and row.entered_at == utc("2026-12-01 20:00")

        report = presence.report(utc("2026-12-02 00:30"))
        assert report.is_night and report.inside[0].late_night
        assert report.inside[0].since == utc("2026-12-01 20:00")
        assert report.late_nights[0].night == "2026-12-01"

    body = admin_client.get("/api/admin/presence").json()
    assert {"inside", "members_out", "unregistered_today", "late_nights"} <= body.keys()


def test_presence_lists_who_is_out_and_unregistered_faces(admin_client):
    register(admin_client, RED, full_name="Inside")
    register(admin_client, GREEN, full_name="Outside")
    scan(admin_client, RED)
    scan_capturing(admin_client, BLUE)
    body = admin_client.get("/api/admin/presence").json()
    assert [p["full_name"] for p in body["inside"]] == ["Inside"]
    assert [p["full_name"] for p in body["members_out"]] == ["Outside"]
    assert len(body["unregistered_today"]) == 1


# ------------------------------------------------------------ calendar, points
def _two_members_with_history(client):
    register(client, RED, full_name="Ann")
    register(client, GREEN, full_name="Ben")
    with client.app.state.session_factory() as db:
        ann, ben = db.query(Person).order_by(Person.full_name).all()
        for person in (ann, ben):
            person.created_at = utc("2026-11-01 00:00")
        db.add_all(
            [
                _event(ann, Direction.IN, utc("2026-12-01 16:00")),
                _event(ann, Direction.OUT, utc("2026-12-01 19:10")),  # 3 h 10 min
                _event(ben, Direction.IN, utc("2026-11-30 18:00")),
                # Ben never signed out: the system did, at closing time.
                _event(
                    ben,
                    Direction.OUT,
                    utc("2026-11-30 21:00"),
                    source="auto",
                    reason_code="closing",
                ),
                PointAdjustment(
                    person_id=ann.id,
                    points=20,
                    reason="Pit crew at the regional",
                    created_at=utc("2026-12-01 20:00"),
                ),
            ]
        )
        db.commit()
        return ann.id, ben.id


def test_calendar_day_shows_present_and_absent_members(client):
    _two_members_with_history(client)
    settings = client.app.state.settings
    now = utc("2026-12-02 12:00")
    with client.app.state.session_factory() as db:
        calendar = TeamCalendar(db, settings)
        calendar.set_team_day(date(2026, 12, 1), "Build day")

        day = calendar.day(date(2026, 12, 1), now)
        assert [m.full_name for m in day.present] == ["Ann"]
        assert day.present[0].seconds == 11400
        assert day.present[0].points == 10 + 2 * 3 + 5  # day + 3 full hours + team day
        assert [m.full_name for m in day.absent] == ["Ben"]
        assert day.team_day == "Build day"

        month = calendar.month("2026-12", now)
        assert month.days[0].present == 1 and month.days[0].team_day == "Build day"
        assert month.members == 2 and len(month.days) == 31

        future = calendar.day(date(2026, 12, 20), now)
        assert future.is_future and future.absent == []


def test_points_leaderboard(client):
    ann_id, _ = _two_members_with_history(client)
    settings = client.app.state.settings
    with client.app.state.session_factory() as db:
        TeamCalendar(db, settings).set_team_day(date(2026, 12, 1), "Build day")
        report = Points(db, settings).report("season", utc("2026-12-02 12:00"))
        ann, ben = report.items
        assert (ann.full_name, ann.rank, ann.total) == ("Ann", 1, 21 + 20)
        assert ann.adjustments == 20 and ann.team_days == 5
        # Ben: 3 h on 30 Nov = 10 + 6, minus 5 for not signing out.
        assert (ben.rank, ben.total, ben.penalties) == (2, 11, -5)
        assert (
            Points(db, settings).season_total(db.get(Person, ann_id), utc("2026-12-02 12:00")) == 41
        )


def test_points_api_and_adjustments(admin_client):
    register(admin_client, RED, full_name="Ann")
    person_id = admin_client.get("/api/admin/people").json()[0]["id"]
    added = admin_client.post(
        "/api/admin/points/adjustments",
        json={"person_id": person_id, "points": 15, "reason": "Fixed the drivetrain"},
    ).json()
    assert added["awarded_by"] == "admin" and added["person_name"] == "Ann"
    report = admin_client.get("/api/admin/points", params={"period": "week"}).json()
    assert report["items"][0]["total"] == 15 and report["rules"]["day"] == 10
    zero = admin_client.post(
        "/api/admin/points/adjustments", json={"person_id": person_id, "points": 0, "reason": "x"}
    )
    assert zero.status_code == 422
    assert admin_client.delete(f"/api/admin/points/adjustments/{added['id']}").status_code == 204

    day = admin_client.put("/api/admin/calendar/2026-12-01/team-day", json={"title": "Kickoff"})
    assert day.json()["team_day"] == "Kickoff"
    month = admin_client.get("/api/admin/calendar", params={"month": "2026-12"}).json()
    assert month["days"][0]["team_day"] == "Kickoff"
    cleared = admin_client.delete("/api/admin/calendar/2026-12-01/team-day").json()
    assert cleared["team_day"] is None
    bad = admin_client.get("/api/admin/calendar", params={"month": "December"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_month"


def test_scan_shows_season_points_for_members(client):
    register(client, RED, full_name="Member")
    assert scan(client, RED).json()["points"] == 0


# -------------------------------------------------------------------- export
def test_export_zip_has_every_table_as_csv(admin_client):
    import io
    import zipfile

    _two_members_with_history(admin_client)
    register(admin_client, BLUE, person_type="guest", full_name="=HYPERLINK(evil)")
    response = admin_client.get("/api/admin/export")
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    assert 'filename="fcguestsys-export-' in response.headers["content-disposition"]

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    assert {
        "README.txt",
        "people.csv",
        "access_log.csv",
        "attendance_by_day.csv",
        "hours.csv",
        "points.csv",
        "point_awards.csv",
        "team_days.csv",
        "late_nights.csv",
        "unregistered_faces.csv",
    } <= names
    people = archive.read("people.csv").decode("utf-8")
    assert people.startswith("﻿id,member_id,name,")
    assert "'=HYPERLINK(evil)" in people  # formulas are neutralised
    attendance = archive.read("attendance_by_day.csv").decode("utf-8-sig").splitlines()
    assert attendance[0].startswith("date,name,member_id")
    assert any(line.startswith("2026-12-01,Ann,") for line in attendance)
    assert "Pit crew at the regional" in archive.read("point_awards.csv").decode("utf-8")


def test_automatic_export_once_a_day_and_old_ones_dropped(client, tmp_path):
    from app.services.export import DataExport

    # Its own folder: the watcher may save today's export into the usual one at any moment.
    settings = client.app.state.settings.model_copy(
        update={"auto_export_days": 2, "export_dir": tmp_path / "auto-exports"}
    )
    with client.app.state.session_factory() as db:
        exporter = DataExport(db, settings)
        assert exporter.auto_export(utc("2026-12-01 05:00")) is None  # before the night ends
        first = exporter.auto_export(utc("2026-12-01 06:30"))
        assert first is not None and first.name == "fcguestsys-2026-12-01.zip"
        assert exporter.auto_export(utc("2026-12-01 18:00")) is None  # already done today
        exporter.auto_export(utc("2026-12-02 07:00"))
        exporter.auto_export(utc("2026-12-03 07:00"))
        assert [p.name for p in exporter.archives()] == [
            "fcguestsys-2026-12-03.zip",
            "fcguestsys-2026-12-02.zip",
        ]


def test_export_archives_api(admin_client):
    from app.services.export import DataExport

    settings = admin_client.app.state.settings
    with admin_client.app.state.session_factory() as db:
        DataExport(db, settings).auto_export(utc("2026-12-02 07:00"))
    listing = admin_client.get("/api/admin/exports").json()
    names = [a["name"] for a in listing["archives"]]
    assert "fcguestsys-2026-12-02.zip" in names and listing["keep_days"] == 14
    download = admin_client.get("/api/admin/exports/fcguestsys-2026-12-02.zip")
    assert download.status_code == 200 and download.content[:2] == b"PK"
    assert admin_client.get("/api/admin/exports/..%2F.env").status_code == 404
    assert admin_client.get("/api/admin/exports/nope.zip").json()["code"] == "export_not_found"
