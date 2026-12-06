"""Classes on the calendar, who came, "I can't come", announcements, and a student's own records
on their phone."""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest

from app.models import Absence, AccessEvent, Direction, Person
from app.services.classes import Classes
from app.services.ledger import LocalTime
from tests.conftest import BLUE, GREEN, RED, register
from tests.test_accounts import _sign_in_new
from tests.test_messages import student_phone

YELLOW = (0, 255, 255)
PURPLE = (255, 0, 255)


@pytest.fixture
def settings(settings):
    # A season that started two months ago, so "three days ago" is always in it.
    settings.season_start = date.today() - timedelta(days=60)
    return settings


def _today(client) -> date:
    return LocalTime(client.app.state.settings).local(_now()).date()


def _now():
    from app.models import utcnow

    return utcnow()


def _at(client, day: date, hhmm: str):
    hours, minutes = (int(part) for part in hhmm.split(":"))
    return LocalTime(client.app.state.settings).utc(day, time(hours, minutes))


def _member(admin_client, color, name, subteam, role="student") -> dict:
    person = register(admin_client, color, full_name=name, role=role, subteam=subteam).json()
    person = person["person"]
    admin_client.patch(f"/api/admin/people/{person['id']}", json={"status": "active"})
    with admin_client.app.state.session_factory() as db:  # on the team since the season began
        db.get(Person, person["id"]).created_at = _now() - timedelta(days=50)
        db.commit()
    return person


def _visit(client, person, day, start, end=None, camera=None, source="kiosk"):
    with client.app.state.session_factory() as db:
        row = db.get(Person, person["id"])
        common = dict(person_id=row.id, person_name=row.full_name, person_type=row.person_type)
        db.add(
            AccessEvent(
                **common,
                direction=Direction.IN,
                granted=True,
                camera=camera,
                created_at=_at(client, day, start),
            )
        )
        if end:
            out_day = day + timedelta(days=1) if end <= start else day  # past midnight
            db.add(
                AccessEvent(
                    **common,
                    direction=Direction.OUT,
                    granted=True,
                    source=source,
                    reason_code="closing" if source == "auto" else None,
                    created_at=_at(client, out_day, end),
                )
            )
        db.commit()


def _class(admin_client, day, **fields) -> dict:
    body = {
        "title": "Programming class",
        "subteams": ["programming", "engineering"],
        "day": day.isoformat(),
        "start_time": "19:00",
        "end_time": "21:00",
        **fields,
    }
    answer = admin_client.post("/api/admin/classes", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()


def _team(admin_client):
    return {
        "amy": _member(admin_client, RED, "Amy", "programming"),
        "ben": _member(admin_client, GREEN, "Ben", "programming"),
        "cat": _member(admin_client, BLUE, "Cat", "engineering"),
        "dan": _member(admin_client, YELLOW, "Dan", "marketing"),
        "mia": _member(admin_client, PURPLE, "Mia", "programming", role="mentor"),
    }


def test_a_class_for_two_teams_counts_who_came(admin_client):
    team = _team(admin_client)
    day = _today(admin_client) - timedelta(days=3)
    lesson = _class(admin_client, day, place="Lab 2")
    assert lesson["start_time"] == "19:00" and lesson["subteams"] == ["programming", "engineering"]

    _visit(admin_client, team["amy"], day, "18:50", "21:10", camera="Front door")
    _visit(admin_client, team["ben"], day, "19:30", "20:30")  # late, and left early
    _visit(admin_client, team["dan"], day, "19:00", "20:00")  # marketing: another team
    _visit(admin_client, team["mia"], day, "18:00", "22:00")  # a mentor: not counted
    with admin_client.app.state.session_factory() as db:  # Cat said she can't come
        db.add(Absence(person_id=team["cat"]["id"], day=day, reason="School trip"))
        db.commit()

    url = f"/api/admin/classes/{lesson['id']}/attendance"
    report = admin_client.get(url, params={"day": day.isoformat()}).json()
    summary = report["occurrence"]
    assert (summary["came"], summary["expected"], summary["excused"]) == (2, 3, 1)
    assert (summary["late"], summary["others"], summary["place"]) == (1, 1, "Lab 2")
    assert summary["by_team"] == [
        {"subteam": "programming", "came": 2, "expected": 2},
        {"subteam": "engineering", "came": 0, "expected": 1},
    ]
    rows = {row["full_name"]: row for row in report["expected"]}
    assert set(rows) == {"Amy", "Ben", "Cat"}
    assert rows["Amy"]["status"] == "came" and not rows["Amy"]["late"]
    assert rows["Amy"]["seconds"] == 2 * 3600
    assert rows["Ben"]["late"] and rows["Ben"]["left_early"] and rows["Ben"]["seconds"] == 3600
    assert rows["Cat"]["status"] == "excused" and rows["Cat"]["reason"] == "School trip"
    assert [row["full_name"] for row in report["others"]] == ["Dan"]

    # The calendar shows the class and the absence on that day.
    detail = admin_client.get(f"/api/admin/calendar/{day.isoformat()}").json()
    assert [(c["title"], c["came"], c["expected"]) for c in detail["classes"]] == [
        ("Programming class", 2, 3)
    ]
    assert [(a["full_name"], a["reason"]) for a in detail["absences"]] == [("Cat", "School trip")]
    month = admin_client.get("/api/admin/calendar", params={"month": day.strftime("%Y-%m")}).json()
    [cell] = [d for d in month["days"] if d["date"] == day.isoformat()]
    assert (cell["classes"], cell["absences"]) == (1, 1)


def test_weekly_classes_cancelled_days_and_rules(admin_client):
    day = _today(admin_client) - timedelta(days=14)
    lesson = _class(admin_client, day, weekly=True, until=(day + timedelta(days=14)).isoformat())
    skip = admin_client.post(
        f"/api/admin/classes/{lesson['id']}/skips", json={"day": (day + timedelta(7)).isoformat()}
    )
    assert skip.json()["skipped"] == [(day + timedelta(days=7)).isoformat()]
    url = f"/api/admin/classes/{lesson['id']}/attendance"
    cancelled = admin_client.get(url, params={"day": (day + timedelta(7)).isoformat()}).json()
    assert cancelled["occurrence"]["skipped"] is True
    wrong_day = admin_client.get(url, params={"day": (day + timedelta(days=1)).isoformat()})
    assert wrong_day.status_code == 422 and wrong_day.json()["code"] == "class_not_that_day"
    back = admin_client.delete(f"/api/admin/classes/{lesson['id']}/skips/{day + timedelta(7)}")
    assert back.json()["skipped"] == []

    month = day.strftime("%Y-%m")
    cells = admin_client.get("/api/admin/calendar", params={"month": month}).json()["days"]
    assert sum(c["classes"] for c in cells) >= 1

    bad = admin_client.post(
        "/api/admin/classes",
        json={"title": "X", "day": day.isoformat(), "start_time": "21:00", "end_time": "19:00"},
    )
    assert bad.status_code == 422 and bad.json()["code"] == "class_times"
    bad = admin_client.post(
        "/api/admin/classes",
        json={
            "title": "X",
            "day": day.isoformat(),
            "weekly": True,
            "until": (day - timedelta(days=1)).isoformat(),
            "start_time": "19:00",
            "end_time": "21:00",
        },
    )
    assert bad.status_code == 422 and bad.json()["code"] == "class_until_before_start"

    edited = admin_client.put(
        f"/api/admin/classes/{lesson['id']}",
        json={
            **{k: lesson[k] for k in ("title", "day", "weekly")},
            "start_time": "18:30",
            "end_time": "20:00",
            "subteams": [],
        },
    ).json()
    assert edited["start_time"] == "18:30" and edited["subteams"] == [] and edited["until"] is None

    _, viewer = _sign_in_new(admin_client, "viewer", role="viewer")
    denied = viewer.post(
        "/api/admin/classes",
        json={"title": "Y", "day": day.isoformat(), "start_time": "19:00", "end_time": "20:00"},
    )
    assert denied.status_code == 403 and denied.json()["code"] == "view_only"
    assert len(viewer.get("/api/admin/classes").json()) == 1

    assert admin_client.delete(f"/api/admin/classes/{lesson['id']}").status_code == 204
    gone = admin_client.get(url, params={"day": day.isoformat()})
    assert gone.status_code == 404 and gone.json()["code"] == "class_not_found"


def test_a_student_sees_their_own_records(admin_client):
    team = _team(admin_client)
    today = _today(admin_client)
    day = today - timedelta(days=3)
    _class(admin_client, day)
    _class(admin_client, today + timedelta(days=1), title="Wiring")
    _class(admin_client, today + timedelta(days=2), title="Marketing", subteams=["marketing"])
    _visit(admin_client, team["amy"], day, "18:50", "21:10", camera="Front door")
    _visit(admin_client, team["amy"], day - timedelta(days=1), "19:00", "00:00", source="auto")
    _visit(admin_client, team["ben"], day, "19:00", "20:00")  # someone else's hours
    phone = student_phone(admin_client, team["amy"])

    home = phone.get("/api/student/home").json()
    assert home["me"]["full_name"] == "Amy"
    assert set(home["workshop"]) >= {"students_inside", "mentors_inside", "guests_inside"}
    assert [c["title"] for c in home["next_classes"]] == ["Wiring"]  # not marketing's
    assert home["hours"]["season"] > 0 and home["announcements"] == []

    hours = phone.get("/api/student/hours").json()
    assert hours["days"] == 2 and hours["today"] == 0
    assert sum(w["seconds"] for w in hours["weeks"]) == hours["season"]

    visits = phone.get("/api/student/visits").json()["items"]
    assert [v["day"] for v in visits] == [day.isoformat(), (day - timedelta(days=1)).isoformat()]
    assert visits[0]["camera_in"] == "Front door" and visits[0]["seconds"] == 140 * 60
    assert visits[1]["auto_signed_out"] is True and visits[0]["auto_signed_out"] is False

    points = phone.get("/api/student/points").json()
    report = admin_client.get("/api/admin/points").json()["items"]
    assert points["total"] == next(r["total"] for r in report if r["full_name"] == "Amy")
    assert points["penalties"] == -5 and points["days"][0]["day"] == day.isoformat()

    month = phone.get("/api/student/calendar", params={"month": day.strftime("%Y-%m")}).json()
    [cell] = [d for d in month["days"] if d["date"] == day.isoformat()]
    assert [(c["title"], c["status"]) for c in cell["classes"]] == [("Programming class", "came")]
    assert cell["seconds"] == 140 * 60

    classes = phone.get("/api/student/classes").json()
    assert [(c["title"], c["status"]) for c in classes["past"]] == [("Programming class", "came")]
    assert [c["title"] for c in classes["upcoming"]] == ["Wiring"]
    assert (classes["came"], classes["missed"]) == (1, 0)

    # Only with a linked phone.
    assert admin_client.get("/api/student/home").json()["code"] == "phone_not_linked"


def test_i_cant_come(admin_client):
    team = _team(admin_client)
    phone = student_phone(admin_client, team["cat"])
    tomorrow = _today(admin_client) + timedelta(days=1)
    added = phone.post(
        "/api/student/absences", json={"day": tomorrow.isoformat(), "reason": "Exam"}
    )
    assert added.status_code == 201 and added.json()["reason"] == "Exam"
    again = phone.post(
        "/api/student/absences", json={"day": tomorrow.isoformat(), "reason": " Exam week "}
    )
    assert again.json()["id"] == added.json()["id"] and again.json()["reason"] == "Exam week"
    assert [a["day"] for a in phone.get("/api/student/absences").json()] == [tomorrow.isoformat()]

    for day in (tomorrow - timedelta(days=2), tomorrow + timedelta(days=100)):
        refused = phone.post("/api/student/absences", json={"day": day.isoformat()})
        assert refused.status_code == 422 and refused.json()["code"] == "absence_day"
        assert refused.json()["params"] == {"days": 90}

    listed = admin_client.get("/api/admin/absences").json()
    assert [(a["full_name"], a["subteam"], a["reason"]) for a in listed] == [
        ("Cat", "engineering", "Exam week")
    ]

    # A class that day: once it is over, Cat is excused, not missing.
    lesson = _class(admin_client, tomorrow)
    with admin_client.app.state.session_factory() as db:
        classes = Classes(db, admin_client.app.state.settings)
        after = _at(admin_client, tomorrow, "22:00")
        report = classes.attendance(lesson["id"], tomorrow, now=after)
        rows = {r.full_name: r.status for r in report.expected}
        assert rows == {"Amy": "missed", "Ben": "missed", "Cat": "excused"}
        before = classes.attendance(
            lesson["id"], tomorrow, now=_at(admin_client, tomorrow, "19:30")
        )
        assert {r.status for r in before.expected} == {"pending", "excused"}

    other = student_phone(admin_client, team["amy"])
    refused = other.delete(f"/api/student/absences/{added.json()['id']}")
    assert refused.status_code == 404 and refused.json()["code"] == "absence_not_found"
    assert phone.delete(f"/api/student/absences/{added.json()['id']}").status_code == 204
    assert phone.get("/api/student/absences").json() == []


def test_announcements_reach_the_right_students(admin_client):
    team = _team(admin_client)
    everyone = admin_client.post("/api/admin/announcements", json={"body": " No class Friday "})
    assert everyone.status_code == 201 and everyone.json()["body"] == "No class Friday"
    engineering = admin_client.post(
        "/api/admin/announcements",
        json={"body": "Bring safety glasses", "subteams": ["engineering"]},
    ).json()
    assert engineering["subteams"] == ["engineering"] and engineering["author_name"] == "admin"

    amy = student_phone(admin_client, team["amy"])
    cat = student_phone(admin_client, team["cat"])
    assert [a["body"] for a in amy.get("/api/student/announcements").json()] == ["No class Friday"]
    assert [a["body"] for a in cat.get("/api/student/announcements").json()] == [
        "Bring safety glasses",
        "No class Friday",
    ]
    assert cat.get("/api/student/me").json()["latest_announcement"]["id"] == engineering["id"]
    assert amy.get("/api/student/me").json()["latest_announcement"]["body"] == "No class Friday"

    blank = admin_client.post("/api/admin/announcements", json={"body": "   "})
    assert blank.status_code == 422
    _, viewer = _sign_in_new(admin_client, "viewer", role="viewer")
    assert viewer.post("/api/admin/announcements", json={"body": "Hi"}).status_code == 403
    assert len(viewer.get("/api/admin/announcements").json()) == 2

    url = f"/api/admin/announcements/{engineering['id']}"
    assert admin_client.delete(url).status_code == 204
    assert admin_client.delete(url).json()["code"] == "announcement_not_found"
    assert [a["body"] for a in cat.get("/api/student/announcements").json()] == ["No class Friday"]


def test_the_phone_hears_about_each_sign_in_and_sign_out(admin_client):
    from tests.conftest import scan

    team = _team(admin_client)
    phone = student_phone(admin_client, team["amy"])
    assert phone.get("/api/student/me").json()["last_passage"] is None
    assert scan(admin_client, RED, camera="Front door").json()["access"]["direction"] == "in"
    passage = phone.get("/api/student/me").json()["last_passage"]
    assert passage["direction"] == "in" and passage["camera"] == "Front door"
    assert passage["auto"] is False and passage["by_mentor"] is False
    home = phone.get("/api/student/home").json()
    assert home["me"]["is_inside"] and home["workshop"]["students_inside"] == 1
