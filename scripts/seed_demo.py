#!/usr/bin/env python3
"""Fill an empty database with realistic demo people and a day of access history.

Two data sets with the same story: English names, or Traditional Chinese names for an office
in Taiwan (``--lang zh-Hant``; the default follows FC_DEFAULT_LANGUAGE).

Demo profiles have no face samples, so they cannot be recognized at the kiosk. Add photos for
any of them from the admin panel (People -> open a person -> Use this camera), or register
real people at the kiosk alongside them.

Usage:  python scripts/seed_demo.py [--lang en|zh-Hant] [--force]
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import create_db_engine, create_session_factory, upgrade_schema
from app.models import AccessEvent, Direction, Person, PersonStatus, PersonType, utcnow

GUEST = PersonType.GUEST
PENDING = PersonStatus.PENDING
DISABLED = PersonStatus.DISABLED


@dataclass(frozen=True)
class Demo:
    key: str  # shared by both languages, so the access history is the same
    name: str
    member_id: str | None
    title: str | None
    department: str | None
    description: str | None = None
    person_type: PersonType = PersonType.USER
    status: PersonStatus = PersonStatus.ACTIVE
    host: str | None = None
    purpose: str | None = None
    pass_hours: float | None = None  # guests: hours until the pass ends (negative = expired)


PEOPLE_EN = [
    Demo(
        "priya",
        "Priya Raman",
        "EMP-2041",
        "Facilities Manager",
        "Operations",
        "Keyholder for the loading bay. Ask her about parking permits.",
    ),
    Demo(
        "daniel",
        "Daniel Okafor",
        "EMP-1187",
        "Finance Lead",
        "Finance",
        "Hosts supplier reviews on Thursdays, room 3.12.",
    ),
    Demo("meilin", "Mei Lin Zhou", "EMP-2290", "Senior Backend Engineer", "Platform"),
    Demo(
        "tomas",
        "Tomás Herrera",
        "EMP-1832",
        "Office Coordinator",
        "Operations",
        "First aider for Level 1.",
    ),
    Demo(
        "hanna",
        "Hanna Virtanen",
        "EMP-2317",
        "Product Designer",
        "Design",
        "Registered at the kiosk on her first day.",
        status=PENDING,
    ),
    Demo(
        "samuel",
        "Samuel Adeyemi",
        "EMP-0964",
        "IT Support Specialist",
        "IT",
        "Contract ended 28 Nov.",
        status=DISABLED,
    ),
    Demo(
        "clara",
        "Clara Jensen",
        None,
        None,
        "Northwind Logistics",
        person_type=GUEST,
        host="Daniel Okafor",
        purpose="Quarterly supplier review",
        pass_hours=6,
    ),
    Demo(
        "rahul",
        "Rahul Mehta",
        None,
        None,
        None,
        person_type=GUEST,
        host="Mei Lin Zhou",
        purpose="Backend engineer interview, round 2",
        pass_hours=3,
    ),
    Demo(
        "jonas",
        "Jonas Weber",
        None,
        None,
        "Kessler Elevator Service",
        person_type=GUEST,
        host="Priya Raman",
        purpose="Lift 2 annual inspection",
        pass_hours=-2,
    ),
]

PEOPLE_ZH = [
    Demo("priya", "林怡君", "EMP-2041", "總務經理", "行政部", "卸貨區鑰匙由她保管，停車證請找她。"),
    Demo(
        "daniel", "陳志明", "EMP-1187", "財務主管", "財務部", "每週四在 3.12 會議室與供應商開會。"
    ),
    Demo("meilin", "張雅婷", "EMP-2290", "資深後端工程師", "平台部"),
    Demo("tomas", "黃冠宇", "EMP-1832", "行政專員", "行政部", "一樓急救人員。"),
    Demo(
        "hanna",
        "吳佩珊",
        "EMP-2317",
        "產品設計師",
        "設計部",
        "到職第一天在報到機自行登錄。",
        status=PENDING,
    ),
    Demo(
        "samuel",
        "劉家豪",
        "EMP-0964",
        "資訊支援專員",
        "資訊部",
        "合約已於 11 月 28 日結束。",
        status=DISABLED,
    ),
    Demo(
        "clara",
        "王雅雯",
        None,
        None,
        "北風物流",
        person_type=GUEST,
        host="陳志明",
        purpose="季度供應商檢討會議",
        pass_hours=6,
    ),
    Demo(
        "rahul",
        "李承恩",
        None,
        None,
        None,
        person_type=GUEST,
        host="張雅婷",
        purpose="後端工程師第二輪面試",
        pass_hours=3,
    ),
    Demo(
        "jonas",
        "蔡明哲",
        None,
        None,
        "凱斯勒電梯維修",
        person_type=GUEST,
        host="林怡君",
        purpose="二號電梯年度檢查",
        pass_hours=-2,
    ),
]

DATASETS = {"en": PEOPLE_EN, "zh-Hant": PEOPLE_ZH}
PEOPLE = PEOPLE_EN  # backwards-compatible name

# (minutes ago, person key, direction, admitted)
EVENTS = [
    (512, "priya", Direction.IN, True),
    (478, "tomas", Direction.IN, True),
    (455, "meilin", Direction.IN, True),
    (431, "daniel", Direction.IN, True),
    (390, "jonas", Direction.IN, True),
    (301, "samuel", Direction.IN, False),
    (248, "rahul", Direction.IN, True),
    (176, "rahul", Direction.OUT, True),
    (122, "jonas", Direction.OUT, True),
    (95, "clara", Direction.IN, True),
    (64, "hanna", Direction.IN, False),
    (41, "meilin", Direction.OUT, True),
    (12, "jonas", Direction.IN, False),
]


def _on_file_for(demo: Demo) -> timedelta:
    """How long ago the profile was created: staff for weeks, newcomers and guests today."""
    if demo.person_type == GUEST or demo.status == PENDING:
        return timedelta(hours=9)
    return timedelta(days=30 + len(demo.key))


def _refusal(person: Person) -> tuple[str, str]:
    """(reason_code, log text) matching what the kiosk would record."""
    if person.status == DISABLED:
        return "disabled", "Access disabled by an administrator."
    if person.status == PENDING:
        return "pending", "Profile awaiting administrator approval."
    return "expired", f"Guest pass expired {person.valid_until:%d %b %Y %H:%M} UTC."


def seed(db: Session, lang: str = "en") -> tuple[int, int]:
    now = utcnow()
    people: dict[str, Person] = {}
    for demo in DATASETS[lang]:
        person = Person(
            person_type=demo.person_type,
            status=demo.status,
            full_name=demo.name,
            member_id=demo.member_id,
            job_title=demo.title,
            department=demo.department,
            description=demo.description,
            host_name=demo.host,
            visit_purpose=demo.purpose,
            valid_until=now + timedelta(hours=demo.pass_hours) if demo.pass_hours else None,
            created_at=now - _on_file_for(demo),
        )
        db.add(person)
        db.flush()
        if not person.member_id:
            person.member_id = f"G-{person.id:05d}"
        people[demo.key] = person

    for minutes, key, direction, granted in EVENTS:
        person = people[key]
        at = now - timedelta(minutes=minutes)
        reason_code, reason = (None, None) if granted else _refusal(person)
        db.add(
            AccessEvent(
                person_id=person.id,
                person_name=person.full_name,
                person_type=person.person_type,
                direction=direction,
                granted=granted,
                reason=reason,
                reason_code=reason_code,
                similarity=round(0.71 + (minutes % 23) / 100, 2),
                created_at=at,
            )
        )
        if granted:
            person.is_inside = direction == Direction.IN
            person.last_seen_at = at

    db.commit()
    return len(people), len(EVENTS)


def main() -> int:
    settings = get_settings()
    default_lang = "zh-Hant" if settings.default_language == "zh-Hant" else "en"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--lang",
        choices=sorted(DATASETS),
        default=default_lang,
        help=f"names and job titles to use (default: {default_lang})",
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
        names = {p.name for p in DATASETS[args.lang]}
        if db.scalar(select(func.count(Person.id)).where(Person.full_name.in_(names))):
            print("Demo people are already present; nothing to do.")
            return 1
        people, events = seed(db, args.lang)
    print(
        f"Added {people} demo people ({args.lang}) and {events} access events "
        f"to {settings.database_url}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
