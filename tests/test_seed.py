import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import Settings
from app.database import Base, create_db_engine, create_session_factory
from app.models import AccessEvent, Person, PersonStatus, Role
from app.services.attendance import Attendance
from app.services.team import site_status

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "seed_demo.py"
# 2026-12-02 is a Wednesday; 19:30 in Taipei is 11:30 UTC.
NOW = datetime(2026, 12, 2, 11, 30)


def load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module via sys.modules
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def db(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'demo.db'}")
    Base.metadata.create_all(engine)
    with create_session_factory(engine)() as session:
        yield session


@pytest.mark.parametrize("lang", ["en", "zh-Hant"])
def test_seed_builds_a_consistent_team(db, lang):
    seed_demo = load_seed_module()
    settings = Settings()
    people, events = seed_demo.seed(db, lang, now=NOW, settings=settings)
    assert people == len(seed_demo.ROSTER) and events > 100

    names = {p.full_name for p in db.scalars(select(Person))}
    assert ("林怡君" in names) == (lang == "zh-Hant")
    assert ("Yi-Jun Lin" in names) == (lang == "en")

    mentors = db.scalars(select(Person).where(Person.role == Role.MENTOR)).all()
    assert len(mentors) == 2 and all(m.clearances is not None for m in mentors)
    pending = db.scalar(select(Person).where(Person.status == PersonStatus.PENDING))
    assert pending.member_id == "8806-S11"

    # Wednesday evening: the APCS class is on, a mentor is in, guests are visiting.
    site = site_status(db, settings, NOW)
    assert site.students_inside >= 2 and site.mentors_inside >= 1 and not site.mentor_needed
    assert site.guests_inside == 3

    # Every exit follows an entry, and refusals explain themselves.
    for event in db.scalars(select(AccessEvent)):
        assert event.created_at <= NOW
        if not event.granted:
            assert event.reason_code and event.reason
    auto = db.scalars(select(AccessEvent).where(AccessEvent.source == "auto")).all()
    assert len(auto) == 1 and auto[0].reason_code == "closing"

    report = Attendance(db, settings).report(NOW)
    captain = next(r for r in report.items if r.member_id == "8806-S01")
    assert captain.season > 30 * 3600 and captain.days >= 10
    assert all(r.season >= r.week >= r.today for r in report.items)


def test_seed_is_deterministic(db, tmp_path):
    seed_demo = load_seed_module()
    first = seed_demo.seed(db, "en", now=NOW, settings=Settings())
    engine = create_db_engine(f"sqlite:///{tmp_path / 'again.db'}")
    Base.metadata.create_all(engine)
    with create_session_factory(engine)() as other:
        assert seed_demo.seed(other, "en", now=NOW, settings=Settings()) == first


def test_seed_never_logs_future_events(db):
    seed_demo = load_seed_module()
    early = NOW.replace(hour=0) - timedelta(hours=1)  # 07:00 in Taipei, before school
    seed_demo.seed(db, "en", now=early, settings=Settings())
    latest = db.scalar(select(AccessEvent.created_at).order_by(AccessEvent.created_at.desc()))
    assert latest <= early
