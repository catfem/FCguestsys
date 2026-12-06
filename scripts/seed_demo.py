#!/usr/bin/env python3
"""Fill an empty database with a demo Team 8806 roster and three weeks of workshop attendance.

Everyone here is fictional. Two versions with the same story: Traditional Chinese names
(``--lang zh-Hant``) or their English spellings (``--lang en``); the default follows
FC_DEFAULT_LANGUAGE.

The schedule mirrors the team's real one: weekday evenings after school until 21:00, the
Wednesday-night APCS class for 電控組, and Saturday build days for 工程組. Also: Saturdays marked
as team days, one late build night past midnight, a few points mentors awarded by hand, and two
faces the kiosk did not recognise (shown with a placeholder silhouette, as the demo has no
real photos).

Demo profiles have no face samples, so they cannot be recognized at the kiosk. Add photos for
any of them from the admin panel (People -> open a person -> Use this camera), or register
real people at the kiosk alongside them.

Usage:  python scripts/seed_demo.py [--lang en|zh-Hant] [--force]
"""

from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.imaging import embedding_to_bytes, encode_jpeg
from app.database import create_db_engine, create_session_factory, upgrade_schema
from app.models import (
    Absence,
    AccessEvent,
    Announcement,
    ClassSkip,
    Direction,
    LateNight,
    Person,
    PersonStatus,
    PersonType,
    PointAdjustment,
    Role,
    TeamClass,
    TeamDay,
    UnknownFace,
    UnknownSample,
    utcnow,
)

USER, GUEST = PersonType.USER, PersonType.GUEST


@dataclass(frozen=True)
class Demo:
    key: str
    name_zh: str
    name_en: str
    person_type: PersonType
    role: Role
    subteam: str | None = None
    member_id: str | None = None
    title: tuple[str, str] | None = None  # (zh, en)
    unit: tuple[str, str] | None = None  # class / organisation (zh, en)
    note: tuple[str, str] | None = None
    status: PersonStatus = PersonStatus.ACTIVE
    host: str | None = None  # key of the member they visit
    purpose: tuple[str, str] | None = None
    pass_hours: float | None = None  # guests: hours from now until the pass ends
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)  # regular workshop days (Mon=0)
    attendance: float = 0.8  # chance of coming on a regular day


ROSTER = [
    Demo(
        "captain",
        "林怡君",
        "Yi-Jun Lin",
        USER,
        Role.STUDENT,
        "engineering",
        "8806-S01",
        ("隊長", "Captain"),
        ("高二忠", "Class 201"),
        ("工作室急救人員。", "First aider for the workshop."),
        weekdays=(0, 1, 2, 3, 4, 5),
        attendance=0.95,
    ),
    Demo(
        "prog_lead",
        "陳品妤",
        "Pin-Yu Chen",
        USER,
        Role.STUDENT,
        "programming",
        "8806-S02",
        ("電控組長", "Programming & electrical lead"),
        ("高二孝", "Class 202"),
        None,
        weekdays=(0, 1, 2, 3, 4),
        attendance=0.9,
    ),
    Demo(
        "mkt_lead",
        "張芷瑄",
        "Chih-Hsuan Chang",
        USER,
        Role.STUDENT,
        "marketing",
        "8806-S03",
        ("行銷組長", "Marketing lead"),
        ("高二仁", "Class 203"),
        ("贊助企劃書窗口。", "Owns the sponsorship proposal."),
        weekdays=(0, 2, 4),
        attendance=0.85,
    ),
    Demo(
        "cad",
        "李宜蓁",
        "Yi-Chen Lee",
        USER,
        Role.STUDENT,
        "engineering",
        "8806-S05",
        ("CAD 負責人", "CAD lead"),
        ("高三平", "Class 302"),
        None,
        weekdays=(1, 3, 5),
        attendance=0.8,
    ),
    Demo(
        "builder",
        "黃郁晴",
        "Yu-Ching Huang",
        USER,
        Role.STUDENT,
        "engineering",
        "8806-S07",
        None,
        ("高一愛", "Class 104"),
        None,
        weekdays=(0, 1, 3, 4, 5),
        attendance=0.75,
    ),
    Demo(
        "wiring",
        "王若涵",
        "Jo-Han Wang",
        USER,
        Role.STUDENT,
        "programming",
        "8806-S09",
        None,
        ("高一信", "Class 105"),
        None,
        weekdays=(1, 2, 4),
        attendance=0.7,
    ),
    Demo(
        "rookie",
        "吳思妤",
        "Szu-Yu Wu",
        USER,
        Role.STUDENT,
        "marketing",
        "8806-S11",
        None,
        ("高一和", "Class 106"),
        ("本週在報到機自行登錄。", "Registered at the kiosk this week."),
        status=PersonStatus.PENDING,
        weekdays=(),
        attendance=0,
    ),
    Demo(
        "teacher",
        "陳建宏",
        "Chien-Hung Chen",
        USER,
        Role.MENTOR,
        "engineering",
        "8806-M01",
        ("指導老師 · 物理科", "Teacher mentor · physics"),
        ("天主教崇光高級中學", "Our Lady of Providence HS"),
        ("大型機具鑰匙保管人。", "Keeps the key to the large machine tools."),
        weekdays=(0, 1, 2, 3, 4, 5),
        attendance=0.9,
    ),
    Demo(
        "industry",
        "蔡雅雯",
        "Ya-Wen Tsai",
        USER,
        Role.MENTOR,
        "programming",
        "8806-M02",
        ("業師 · 軟體工程師", "Industry mentor · software engineer"),
        None,
        ("週三晚上 APCS 程式課講師。", "Teaches the Wednesday-night APCS class."),
        weekdays=(2,),
        attendance=0.95,
    ),
    Demo(
        "visiting",
        "劉家瑋",
        "Chia-Wei Liu",
        GUEST,
        Role.VISITING_TEAM,
        unit=("明德高中機器人隊", "Mingde High School robotics"),
        host="captain",
        purpose=("交流：Swerve 底盤調校", "Team exchange: swerve drive tuning"),
        pass_hours=4,
    ),
    Demo(
        "sponsor",
        "許文馨",
        "Wen-Hsin Hsu",
        GUEST,
        Role.SPONSOR,
        unit=("北風物流", "Northwind Logistics"),
        host="mkt_lead",
        purpose=("贊助夥伴期中進度報告", "Mid-season progress report for sponsors"),
        pass_hours=-3,
    ),
    Demo(
        "parent",
        "黃美玲",
        "Mei-Ling Huang",
        GUEST,
        Role.PARENT,
        host="builder",
        purpose=("參觀工作室並接送", "Visiting the workshop and picking up"),
        pass_hours=2,
    ),
    Demo(
        "alumni",
        "鄭雅文",
        "Ya-Wen Cheng",
        GUEST,
        Role.ALUMNI,
        unit=("2023 屆校友", "Class of 2023"),
        host="teacher",
        purpose=("回來分享電路設計經驗", "Back to share circuit design tips"),
        pass_hours=3,
    ),
]

# Kept for older callers and tests: the keys and names of the default (English) data.
PEOPLE = ROSTER


class Clock:
    """Local workshop time ↔ naive UTC, as stored in the database."""

    def __init__(self, settings: Settings, now: datetime) -> None:
        self.tz = settings.tz
        self.closing = settings.closing_time
        self.now = now
        self.today = now.replace(tzinfo=UTC).astimezone(self.tz).date()

    def at(self, day: date, clock: time) -> datetime:
        return datetime.combine(day, clock, tzinfo=self.tz).astimezone(UTC).replace(tzinfo=None)

    def closing_on(self, day: date) -> datetime:
        """Closing time of that workshop day: 00:00 (the default) is the midnight after it."""
        return self.at(day + timedelta(days=1) if self.closing < time(6) else day, self.closing)


LATE_NIGHT_DAYS_AGO = 3


def _visits(
    demo: Demo, clock: Clock, rng: random.Random
) -> list[tuple[datetime, datetime | None, bool]]:
    """(entered, left or None if still inside, left_automatically) for the last three weeks."""
    if demo.person_type != USER or not demo.weekdays:
        return []
    visits = []
    for back in range(21, -1, -1):
        day = clock.today - timedelta(days=back)
        # The builder forgot to sign out yesterday: always present, so the demo shows one
        # automatic sign-out at closing time.
        forgot = demo.key == "builder" and back == 1
        if demo.key == "builder" and back == LATE_NIGHT_DAYS_AGO:
            # A late build night: in at 19:00, signed out properly at 00:40 the next day.
            next_day = day + timedelta(days=1)
            visits.append((clock.at(day, time(19, 0)), clock.at(next_day, time(0, 40)), False))
            continue
        if not forgot and (day.weekday() not in demo.weekdays or rng.random() > demo.attendance):
            continue
        if day.weekday() == 5:  # Saturday build day
            start = time(9, rng.choice((0, 10, 20, 30)))
            end = time(rng.choice((15, 16, 17)), rng.choice((0, 15, 30, 45)))
        elif day.weekday() == 2 and demo.subteam == "programming":  # Wednesday APCS class
            start, end = time(18, rng.choice((15, 25))), time(21, 0)
        else:
            start = time(16, rng.choice((20, 30, 40, 50)))
            end = time(rng.choice((19, 20, 20, 21)), rng.choice((0, 10, 30, 45)))
        entered = clock.at(day, start)
        left = min(clock.at(day, end), clock.closing_on(day))
        if back == 0:
            if entered >= clock.now:
                continue
            visits.append((entered, None if left > clock.now else left, False))
        elif back == 1 and demo.key == "builder":
            visits.append((entered, clock.closing_on(day), True))  # forgot to sign out
        else:
            visits.append((entered, left, False))
    return visits


def seed(
    db: Session, lang: str = "en", now: datetime | None = None, settings: Settings | None = None
):
    settings = settings or get_settings()
    now = now or utcnow()
    clock = Clock(settings, now)
    rng = random.Random(8806)  # same demo every time
    zh = lang == "zh-Hant"

    def pick(pair: tuple[str, str]) -> str:
        return pair[0] if zh else pair[1]

    people: dict[str, Person] = {}
    for demo in ROSTER:
        name = demo.name_zh if zh else demo.name_en
        person = Person(
            person_type=demo.person_type,
            role=demo.role,
            subteam=demo.subteam,
            status=demo.status,
            full_name=name,
            member_id=demo.member_id,
            job_title=pick(demo.title) if demo.title else None,
            department=pick(demo.unit) if demo.unit else None,
            description=pick(demo.note) if demo.note else None,
            visit_purpose=pick(demo.purpose) if demo.purpose else None,
            valid_until=now + timedelta(hours=demo.pass_hours) if demo.pass_hours else None,
            created_at=now
            - (timedelta(days=4) if demo.status == PersonStatus.PENDING else timedelta(days=60)),
        )
        db.add(person)
        db.flush()
        if not person.member_id:
            person.member_id = f"G-{person.id:05d}"
        people[demo.key] = person
    for demo in ROSTER:
        if demo.host:
            people[demo.key].host_name = people[demo.host].full_name

    events: list[AccessEvent] = []

    def log(person: Person, direction: Direction, at: datetime, **extra) -> None:
        events.append(
            AccessEvent(
                person_id=person.id,
                person_name=person.full_name,
                person_type=person.person_type,
                direction=direction,
                granted=extra.pop("granted", True),
                similarity=round(rng.uniform(0.74, 0.97), 2),
                created_at=at,
                **extra,
            )
        )

    for demo in ROSTER:
        person = people[demo.key]
        for entered, left, automatic in _visits(demo, clock, rng):
            log(person, Direction.IN, entered)
            if left is None:
                person.is_inside = True
                person.last_seen_at = entered
                continue
            if automatic:
                log(
                    person,
                    Direction.OUT,
                    left,
                    source="auto",
                    reason_code="closing",
                    reason=f"Never signed out; counted until closing time ({clock.closing:%H:%M}).",
                )
            else:
                log(person, Direction.OUT, left)
            person.last_seen_at = left

    # Guests today, and two refusals the admin panel should explain.
    today = clock.today
    for key, start in (
        ("visiting", time(16, 40)),
        ("parent", time(18, 50)),
        ("alumni", time(17, 5)),
    ):
        at = clock.at(today, start)
        if at < now:
            log(people[key], Direction.IN, at)
            people[key].is_inside = True
            people[key].last_seen_at = at
    sponsor_at = clock.at(today - timedelta(days=1), time(19, 30))
    log(people["sponsor"], Direction.IN, sponsor_at)
    log(people["sponsor"], Direction.OUT, sponsor_at + timedelta(minutes=55))
    people["sponsor"].last_seen_at = sponsor_at + timedelta(minutes=55)
    rookie_at = clock.at(today - timedelta(days=1), time(16, 45))
    log(
        people["rookie"],
        Direction.IN,
        rookie_at,
        granted=False,
        reason_code="pending",
        reason="Profile awaiting administrator approval.",
    )

    _extras(db, people, events, clock, zh)
    db.add_all(events)
    db.commit()
    return len(people), len(events)


def _silhouette(shade: int) -> np.ndarray:
    """A plain head-and-shoulders placeholder: the demo has no real photos of strangers."""
    image = np.full((112, 112, 3), 32, dtype=np.uint8)
    cv2.ellipse(image, (56, 120), (46, 34), 0, 180, 360, (shade, shade, shade + 6), -1)
    cv2.circle(image, (56, 48), 22, (shade + 14, shade + 14, shade + 20), -1)
    return image


def _classes(db: Session, people: dict[str, Person], clock: Clock, zh: bool) -> None:
    """A weekly class for each subteam and a team meeting, a cancelled week, two students who
    can't come and two announcements."""
    today = clock.today
    start = today - timedelta(days=21)
    lessons = []
    MEET, LAB, SHOP = (
        ("會議室", "Meeting room"),
        ("電腦教室", "Computer lab"),
        ("工作室", "Workshop"),
    )
    for weekday, title, teams, begins, ends, place in (
        (0, ("贊助簡報練習", "Sponsor pitch practice"), "marketing", time(17), time(18), MEET),
        (1, ("CAD 入門", "CAD basics"), "engineering", time(17), time(19), LAB),
        (2, ("APCS 複習", "APCS review"), "programming", time(18), time(20), SHOP),
        (4, ("全隊會議", "Team meeting"), "", time(17, 30), time(18), SHOP),
    ):
        first = start + timedelta(days=(weekday - start.weekday()) % 7)
        lesson = TeamClass(
            title=title[0] if zh else title[1],
            subteams=teams,
            day=first,
            weekly=True,
            start_time=begins,
            end_time=ends,
            place=place[0] if zh else place[1],
            note=("請帶筆電。" if zh else "Bring your laptop.") if teams == "engineering" else None,
            created_by="admin",
        )
        db.add(lesson)
        lessons.append(lesson)
    db.flush()
    apcs = lessons[2]
    last_week = apcs.day + timedelta(days=14)
    db.add(ClassSkip(class_id=apcs.id, day=last_week))  # exam week

    soon = today + timedelta(days=1)
    for key, day, reason in (
        ("mkt_lead", today + timedelta(days=(0 - today.weekday()) % 7 or 7), ("段考", "Exam")),
        ("cad", soon, ("看醫生", "Doctor's appointment")),
    ):
        db.add(Absence(person_id=people[key].id, day=day, reason=reason[0] if zh else reason[1]))

    for body, teams, hours_ago in (
        (
            (
                "週六機器人發表會，請在 9:00 前到工作室。",
                "Robot reveal on Saturday: be in at 9:00.",
            ),
            "",
            5,
        ),
        (
            ("CNC 區域一定要戴護目鏡。", "Wear safety glasses in the CNC area, every time."),
            "engineering",
            30,
        ),
    ):
        db.add(
            Announcement(
                body=body[0] if zh else body[1],
                subteams=teams,
                author_name="admin",
                created_at=clock.now - timedelta(hours=hours_ago),
            )
        )


def _extras(db: Session, people: dict[str, Person], events: list, clock: Clock, zh: bool) -> None:
    """Team days, classes, a late night, hand-awarded points and two unregistered faces."""
    now, today = clock.now, clock.today
    _classes(db, people, clock, zh)
    # Saturdays are team build days; the next one is the robot reveal.
    for back in range(21, -1, -1):
        day = today - timedelta(days=back)
        if day.weekday() == 5:
            db.add(TeamDay(day=day, title="製作日" if zh else "Build day"))
    next_saturday = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
    db.add(TeamDay(day=next_saturday, title="機器人發表會" if zh else "Robot reveal"))

    late = today - timedelta(days=LATE_NIGHT_DAYS_AGO)
    builder = people["builder"]
    db.add(
        LateNight(
            person_id=builder.id,
            person_name=builder.full_name,
            night=late,
            entered_at=clock.at(late, time(19, 0)),
            noted_at=clock.at(late + timedelta(days=1), time(0, 1)),
        )
    )

    for key, points, reason, days_ago in (
        ("captain", 20, ("帶頭重做底盤", "Led the drivetrain rebuild"), 2),
        ("prog_lead", 10, ("主持 APCS 複習課", "Ran the APCS review session"), 5),
        ("cad", 15, ("完成機構 CAD 定稿", "Finished the intake CAD"), 9),
        ("builder", -5, ("CNC 區域未整理", "Left the CNC area untidy"), 1),
    ):
        db.add(
            PointAdjustment(
                person_id=people[key].id,
                points=points,
                reason=reason[0] if zh else reason[1],
                awarded_by="admin",
                created_at=now - timedelta(days=days_ago, hours=3),
            )
        )

    rng = np.random.default_rng(8806)
    for shade, first_seen, last_seen, sightings in (
        (92, now - timedelta(hours=1, minutes=10), now - timedelta(minutes=50), 2),
        (70, now - timedelta(days=3, hours=2), now - timedelta(days=3, hours=2), 1),
    ):
        vector = rng.normal(size=128).astype(np.float32)
        face = UnknownFace(
            token=f"demo{shade:04d}".ljust(32, "0"),
            first_seen_at=first_seen,
            last_seen_at=last_seen,
            sightings=sightings,
        )
        face.samples.append(
            UnknownSample(
                embedding=embedding_to_bytes(vector / np.linalg.norm(vector)),
                thumbnail=encode_jpeg(_silhouette(shade)),
                detection_score=0.93,
            )
        )
        db.add(face)
        db.flush()
        for at in {first_seen, last_seen}:
            events.append(
                AccessEvent(
                    person_id=None,
                    person_name=f"Unregistered #{face.id}",
                    person_type=GUEST,
                    direction=Direction.IN,
                    granted=False,
                    reason="Face not on file; photo saved as an unregistered face.",
                    reason_code="unregistered",
                    created_at=at,
                )
            )


def main() -> int:
    settings = get_settings()
    default_lang = "zh-Hant" if settings.default_language == "zh-Hant" else "en"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--lang",
        choices=["en", "zh-Hant"],
        default=default_lang,
        help=f"names and labels to use (default: {default_lang})",
    )
    parser.add_argument("--force", action="store_true", help="seed even if people already exist")
    args = parser.parse_args()

    engine = create_db_engine(settings.database_url)
    upgrade_schema(engine)
    with create_session_factory(engine)() as db:
        existing = db.scalar(select(func.count(Person.id))) or 0
        if existing and not args.force:
            print(
                f"The database already has {existing} people. Use --force to add demo data anyway."
            )
            return 1
        ids = [d.member_id for d in ROSTER if d.member_id]
        if db.scalar(select(func.count(Person.id)).where(Person.member_id.in_(ids))):
            print("Demo people are already present; nothing to do.")
            return 1
        people, events = seed(db, args.lang, settings=settings)
    print(
        f"Added {people} demo people ({args.lang}) and {events} access events "
        f"to {settings.database_url}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
