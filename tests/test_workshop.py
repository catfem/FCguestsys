"""Team 8806 workshop rules: roles, who is in, attendance hours and closing time."""

from datetime import datetime, time, timedelta

import pytest

from app.config import Settings
from app.database import Base, create_db_engine, create_session_factory
from app.models import AccessEvent, Direction, Person, PersonType, Role
from app.services.attendance import Attendance, Visit, visits_from_events
from app.services.team import site_status
from tests.conftest import BLUE, GREEN, RED, make_image, register, scan

# Asia/Taipei is UTC+8 all year, so local 19:00 is 11:00 UTC.
TPE = timedelta(hours=8)


def utc(local: str) -> datetime:
    """Naive UTC for a Taipei wall-clock time like '2026-12-01 19:00'."""
    return datetime.fromisoformat(local) - TPE


# ------------------------------------------------------------------ roles
def test_registration_defaults_and_validates_roles(client):
    student = register(client, RED, full_name="林怡君", subteam="engineering").json()["person"]
    assert student["role"] == "student" and student["subteam"] == "engineering"

    guest = register(client, GREEN, person_type="guest", full_name="訪客", subteam="marketing")
    guest = guest.json()["person"]
    assert guest["role"] == "visitor" and guest["subteam"] is None  # subteams are for members

    wrong = register(client, BLUE, person_type="guest", full_name="X", role="mentor").json()
    assert wrong["code"] == "role_mismatch"


def test_team_members_get_team_numbers(client):
    def member_id(color, **fields):
        return register(client, color, **fields).json()["person"]["member_id"]

    assert member_id(RED, member_id="8806-S07") == "8806-S07"  # typed in: kept
    assert member_id(GREEN) == "8806-S08"  # next after the highest student number
    assert member_id(BLUE, role="mentor") == "8806-M01"


def test_admin_sets_role_and_type_change_resets_member_fields(admin_client):
    files = [("images", ("a.png", make_image(RED), "image/png"))]
    data = {
        "full_name": "黃冠宇",
        "person_type": "user",
        "role": "mentor",
        "subteam": "programming",
        "clearances": ["cnc"],  # machine clearances were removed: ignored
    }
    person = admin_client.post("/api/admin/people", data=data, files=files).json()
    assert person["role"] == "mentor" and person["subteam"] == "programming"
    assert "clearances" not in person

    # App 2.0 still sends clearances with every edit; the rest of the edit must still apply.
    url = f"/api/admin/people/{person['id']}"
    updated = admin_client.patch(url, json={"job_title": "Coach", "clearances": ["cnc"]}).json()
    assert updated["job_title"] == "Coach" and "clearances" not in updated

    as_guest = admin_client.patch(url, json={"person_type": "guest"}).json()
    assert as_guest["role"] == "visitor" and as_guest["subteam"] is None
    assert admin_client.patch(url, json={"role": "student"}).json()["code"] == "role_mismatch"


# ------------------------------------------------------------ site status
def test_site_status_counts_who_is_in(admin_client):
    register(admin_client, RED, full_name="Student")
    mentor = register(admin_client, GREEN, full_name="Mentor").json()["person"]
    admin_client.patch(f"/api/admin/people/{mentor['id']}", json={"role": "mentor"})

    first = scan(admin_client, RED).json()
    assert first["site"]["students_inside"] == 1 and first["site"]["mentors_inside"] == 0
    # Students may be in without a mentor: nothing warns about it.
    assert "mentor_needed" not in first["site"]

    scan(admin_client, GREEN)
    status = admin_client.get("/api/kiosk/status").json()
    assert status == {**status, "students_inside": 1, "mentors_inside": 1}
    assert admin_client.get("/api/admin/stats").json()["site"]["mentors_inside"] == 1


@pytest.mark.parametrize(
    ("closing", "local", "anyone_in", "is_open", "past_closing"),
    [
        ("21:00", "2026-12-02 19:30", False, True, False),  # before closing: open, empty or not
        ("21:00", "2026-12-02 23:38", True, True, True),  # past closing, people in: still open
        ("21:00", "2026-12-02 23:38", False, False, True),  # the last one has left: closed
        ("21:00", "2026-12-03 00:40", True, True, True),  # a late night is past closing too
        ("21:00", "2026-12-03 00:40", False, False, True),
        ("21:00", "2026-12-03 07:00", False, True, False),  # morning: before closing again
        # Midnight (the default) closes the evening before it, not the morning of that date.
        ("00:00", "2026-12-02 23:38", False, True, False),
        ("00:00", "2026-12-03 00:00", True, True, True),
        ("00:00", "2026-12-03 00:40", False, False, True),
        ("00:00", "2026-12-03 05:59", True, True, True),
        ("00:00", "2026-12-03 06:00", False, True, False),
        ("01:30", "2026-12-03 01:00", False, True, False),
        ("01:30", "2026-12-03 01:30", False, False, True),
    ],
)
def test_workshop_stays_open_until_the_last_person_leaves(
    tmp_path, closing, local, anyone_in, is_open, past_closing
):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'site.db'}")
    Base.metadata.create_all(engine)
    with create_session_factory(engine)() as db:
        db.add(Person(full_name="Late builder", person_type=PersonType.USER, is_inside=anyone_in))
        db.commit()
        settings = Settings(_env_file=None, closing_time=closing)
        site = site_status(db, settings, utc(local))
    assert (site.open, site.past_closing, site.closes_at) == (is_open, past_closing, closing)


def test_closing_time_defaults_to_midnight():
    assert Settings(_env_file=None).closing_time == time(0, 0)


def test_manual_presence_change_is_logged(admin_client):
    person = register(admin_client, RED).json()["person"]
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"is_inside": True})
    event = admin_client.get("/api/admin/events").json()["items"][0]
    assert event["source"] == "admin" and event["direction"] == "in" and event["granted"]


# ------------------------------------------------------------------ hours
def _event(person, direction, at, granted=True):
    return AccessEvent(
        person_id=person.id,
        person_name=person.full_name,
        person_type=person.person_type,
        direction=direction,
        granted=granted,
        created_at=at,
    )


def test_visits_pair_entries_and_exits():
    events = [
        AccessEvent(direction=Direction.OUT, granted=True, created_at=utc("2026-12-01 15:00")),
        AccessEvent(direction=Direction.IN, granted=True, created_at=utc("2026-12-01 16:00")),
        AccessEvent(direction=Direction.IN, granted=True, created_at=utc("2026-12-01 16:05")),
        AccessEvent(direction=Direction.IN, granted=False, created_at=utc("2026-12-01 16:30")),
        AccessEvent(direction=Direction.OUT, granted=True, created_at=utc("2026-12-01 18:00")),
        AccessEvent(direction=Direction.IN, granted=True, created_at=utc("2026-12-01 19:00")),
    ]
    visits = visits_from_events(events, open_until=utc("2026-12-01 20:30"))
    assert visits == [
        Visit(utc("2026-12-01 16:00"), utc("2026-12-01 18:00")),
        Visit(utc("2026-12-01 19:00"), utc("2026-12-01 20:30")),
    ]
    assert len(visits_from_events(events, open_until=None)) == 1


def test_hours_today_week_and_season(client):
    register(client, RED, full_name="林怡君")
    settings = client.app.state.settings
    with client.app.state.session_factory() as db:
        person = db.query(Person).one()
        db.add_all(
            [
                _event(person, Direction.IN, utc("2026-11-23 16:00")),  # previous week: 3 h
                _event(person, Direction.OUT, utc("2026-11-23 19:00")),
                _event(person, Direction.IN, utc("2026-11-30 16:30")),  # Monday this week: 4.5 h
                _event(person, Direction.OUT, utc("2026-11-30 21:00")),
                _event(person, Direction.IN, utc("2026-12-01 16:00")),  # today, still inside
            ]
        )
        person.is_inside = True
        db.commit()

        attendance = Attendance(db, settings)
        now = utc("2026-12-01 18:15")
        hours = attendance.summary(person, now)
        assert (hours.today, hours.week, hours.season) == (8100, 8100 + 16200, 8100 + 16200 + 10800)

        report = attendance.report(now)
        assert report.season_start == "2026-09-01" and report.week_start == "2026-11-30"
        assert report.items[0].days == 3 and report.items[0].season == hours.season


def test_hours_report_endpoint_lists_members_only(admin_client):
    register(admin_client, RED, full_name="Student")
    register(admin_client, GREEN, person_type="guest", full_name="Guest")
    scan(admin_client, RED)
    report = admin_client.get("/api/admin/hours").json()
    assert [row["full_name"] for row in report["items"]] == ["Student"]
    assert report["timezone"] == "Asia/Taipei"


def test_scan_shows_hours_for_members_not_guests(client):
    register(client, RED, full_name="Member")
    register(client, GREEN, person_type="guest", full_name="Guest")
    assert scan(client, RED).json()["hours"] == {"today": 0, "week": 0, "season": 0}
    assert scan(client, GREEN).json()["hours"] is None


# --------------------------------------------------------------- closing
def test_auto_sign_out_waits_for_the_end_of_the_night(client):
    register(client, RED, full_name="Late leaver")
    with client.app.state.session_factory() as db:
        person = db.query(Person).one()
        db.add(_event(person, Direction.IN, utc("2026-12-01 19:00")))
        person.is_inside = True
        db.commit()

        attendance = Attendance(db, client.app.state.settings)
        # Still shown as inside after closing and after midnight, so a late stay is visible.
        assert attendance.auto_sign_out(utc("2026-12-01 23:59")) == []
        assert attendance.auto_sign_out(utc("2026-12-02 05:59")) == []
        assert attendance.auto_sign_out(utc("2026-12-02 06:00")) == ["Late leaver"]
        assert attendance.auto_sign_out(utc("2026-12-02 06:30")) == []  # nothing left to do

        last = db.query(AccessEvent).order_by(AccessEvent.id.desc()).first()
        assert last.direction == Direction.OUT and last.source == "auto"
        # Hours stop at closing time (midnight by default), not at 06:00.
        assert last.created_at == utc("2026-12-02 00:00") and last.reason_code == "closing"
        assert db.get(Person, person.id).is_inside is False


def test_auto_sign_out_time_is_configurable(client):
    client.app.state.settings.closing_time = time(21, 0)
    client.app.state.settings.auto_sign_out_time = time(21, 15)
    with client.app.state.session_factory() as db:
        attendance = Attendance(db, client.app.state.settings)
        assert attendance.auto_sign_out_at(utc("2026-12-01 19:00")) == utc("2026-12-01 21:15")


def test_entering_after_closing_lasts_until_midnight(client):
    settings = client.app.state.settings
    settings.closing_time = time(21, 0)
    with client.app.state.session_factory() as db:
        attendance = Attendance(db, settings)
        assert attendance.sign_out_deadline(utc("2026-12-01 21:30")) == utc("2026-12-02 00:00")
        assert attendance.sign_out_deadline(utc("2026-12-01 08:00")) == utc("2026-12-01 21:00")


def test_a_midnight_closing_ends_the_day_that_began(client):
    settings = client.app.state.settings
    settings.closing_time = time(0, 0)
    with client.app.state.session_factory() as db:
        attendance = Attendance(db, settings)
        assert attendance.sign_out_deadline(utc("2026-12-01 08:00")) == utc("2026-12-02 00:00")
        assert attendance.sign_out_deadline(utc("2026-12-01 23:59")) == utc("2026-12-02 00:00")
        assert attendance.auto_sign_out_at(utc("2026-12-01 19:00")) == utc("2026-12-02 06:00")


def test_auto_sign_out_can_be_turned_off(client):
    client.app.state.settings.auto_sign_out = False
    register(client, RED)
    with client.app.state.session_factory() as db:
        person = db.query(Person).one()
        person.is_inside = True
        db.commit()
        assert (
            Attendance(db, client.app.state.settings).auto_sign_out(utc("2026-12-02 03:00")) == []
        )


def test_sign_everyone_out(admin_client):
    register(admin_client, RED)
    register(admin_client, GREEN, person_type="guest")
    scan(admin_client, RED)
    scan(admin_client, GREEN)
    result = admin_client.post("/api/admin/maintenance/sign-out-everyone").json()
    assert result["count"] == 2
    assert admin_client.get("/api/kiosk/status").json()["students_inside"] == 0


def test_mentor_property():
    assert Person(person_type=PersonType.USER, role=Role.MENTOR).is_mentor
    assert not Person(person_type=PersonType.GUEST, role=Role.VISITOR).is_mentor


# --------------------------------------------------------------- settings
def test_env_template_values_parse(monkeypatch):
    import pytest

    from app.config import Settings

    monkeypatch.setenv("FC_SEASON_START", "")
    monkeypatch.setenv("FC_CLOSING_TIME", "20:30")
    settings = Settings(_env_file=None)
    assert settings.season_start is None and settings.closing_time.strftime("%H:%M") == "20:30"
    with pytest.raises(ValueError, match="Unknown time zone"):
        Settings(_env_file=None, timezone="Mars/Olympus")


def test_entering_after_midnight_counts_nothing_unsigned(client):
    register(client, RED, full_name="Night arrival")
    with client.app.state.session_factory() as db:
        person = db.query(Person).one()
        db.add(_event(person, Direction.IN, utc("2026-12-03 00:21")))
        person.is_inside = True
        db.commit()
        attendance = Attendance(db, client.app.state.settings)
        assert attendance.sign_out_deadline(utc("2026-12-03 00:21")) == utc("2026-12-03 00:21")
        assert attendance.auto_sign_out(utc("2026-12-03 05:59")) == []
        assert attendance.auto_sign_out(utc("2026-12-03 06:00")) == ["Night arrival"]
