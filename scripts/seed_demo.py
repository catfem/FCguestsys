#!/usr/bin/env python3
"""Fill an empty database with realistic demo people and a day of access history.

Demo profiles have no face samples, so they cannot be recognized at the kiosk. Add photos for
any of them from the admin panel (People -> open a person -> Use camera), or register real
people at the kiosk alongside them.

Usage:  python scripts/seed_demo.py [--force]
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
from app.database import Base, create_db_engine, create_session_factory
from app.models import (
    AccessEvent,
    Direction,
    Person,
    PersonStatus,
    PersonType,
    utcnow,
)


@dataclass(frozen=True)
class Demo:
    name: str
    member_id: str | None
    title: str | None
    department: str | None
    description: str | None = None
    person_type: PersonType = PersonType.USER
    status: PersonStatus = PersonStatus.ACTIVE
    host: str | None = None
    purpose: str | None = None
    pass_hours: float | None = (
        None  # guests: hours from now until the pass ends (negative = expired)
    )


PEOPLE = [
    Demo(
        "Priya Raman",
        "EMP-2041",
        "Facilities Manager",
        "Operations",
        "Keyholder for the loading bay. Ask her about parking permits.",
    ),
    Demo(
        "Daniel Okafor",
        "EMP-1187",
        "Finance Lead",
        "Finance",
        "Hosts supplier reviews on Thursdays, room 3.12.",
    ),
    Demo("Mei Lin Zhou", "EMP-2290", "Senior Backend Engineer", "Platform"),
    Demo(
        "Tomás Herrera", "EMP-1832", "Office Coordinator", "Operations", "First aider for Level 1."
    ),
    Demo(
        "Hanna Virtanen",
        "EMP-2317",
        "Product Designer",
        "Design",
        "Registered at the kiosk on her first day.",
        status=PersonStatus.PENDING,
    ),
    Demo(
        "Samuel Adeyemi",
        "EMP-0964",
        "IT Support Specialist",
        "IT",
        "Contract ended 28 Nov.",
        status=PersonStatus.DISABLED,
    ),
    Demo(
        "Clara Jensen",
        None,
        None,
        "Northwind Logistics",
        person_type=PersonType.GUEST,
        host="Daniel Okafor",
        purpose="Quarterly supplier review",
        pass_hours=6,
    ),
    Demo(
        "Rahul Mehta",
        None,
        None,
        None,
        person_type=PersonType.GUEST,
        host="Mei Lin Zhou",
        purpose="Backend engineer interview, round 2",
        pass_hours=3,
    ),
    Demo(
        "Jonas Weber",
        None,
        None,
        "Kessler Elevator Service",
        person_type=PersonType.GUEST,
        host="Priya Raman",
        purpose="Lift 2 annual inspection",
        pass_hours=-2,
    ),
]

# (minutes ago, name, direction, granted)
EVENTS = [
    (512, "Priya Raman", Direction.IN, True),
    (478, "Tomás Herrera", Direction.IN, True),
    (455, "Mei Lin Zhou", Direction.IN, True),
    (431, "Daniel Okafor", Direction.IN, True),
    (390, "Jonas Weber", Direction.IN, True),
    (301, "Samuel Adeyemi", Direction.IN, False),
    (248, "Rahul Mehta", Direction.IN, True),
    (176, "Rahul Mehta", Direction.OUT, True),
    (122, "Jonas Weber", Direction.OUT, True),
    (95, "Clara Jensen", Direction.IN, True),
    (64, "Hanna Virtanen", Direction.IN, False),
    (41, "Mei Lin Zhou", Direction.OUT, True),
    (12, "Jonas Weber", Direction.IN, False),
]

REASONS = {
    "Samuel Adeyemi": "Access disabled by an administrator.",
    "Hanna Virtanen": "Profile awaiting administrator approval.",
}


def _on_file_for(demo: Demo) -> timedelta:
    """How long ago the profile was created: staff for weeks, newcomers and guests today."""
    if demo.person_type == PersonType.GUEST or demo.status == PersonStatus.PENDING:
        return timedelta(hours=9)
    return timedelta(days=30 + len(demo.name))


def seed(db: Session) -> tuple[int, int]:
    now = utcnow()
    people: dict[str, Person] = {}
    for demo in PEOPLE:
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
        people[demo.name] = person

    for minutes, name, direction, granted in EVENTS:
        person = people[name]
        at = now - timedelta(minutes=minutes)
        reason = None
        if not granted:
            reason = REASONS.get(name) or (
                f"Guest pass expired {person.valid_until:%d %b %Y %H:%M} UTC."
            )
        db.add(
            AccessEvent(
                person_id=person.id,
                person_name=person.full_name,
                person_type=person.person_type,
                direction=direction,
                granted=granted,
                reason=reason,
                similarity=0.71 + (minutes % 23) / 100,
                created_at=at,
            )
        )
        if granted:
            person.is_inside = direction == Direction.IN
            person.last_seen_at = at

    db.commit()
    return len(people), len(EVENTS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="seed even if people already exist")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with create_session_factory(engine)() as db:
        existing = db.scalar(select(func.count(Person.id))) or 0
        if existing and not args.force:
            print(
                f"The database already has {existing} people. Use --force to add demo data anyway."
            )
            return 1
        names = {p.name for p in PEOPLE}
        if db.scalar(select(func.count(Person.id)).where(Person.full_name.in_(names))):
            print("Demo people are already present; nothing to do.")
            return 1
        people, events = seed(db)
    print(f"Added {people} demo people and {events} access events to {settings.database_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
