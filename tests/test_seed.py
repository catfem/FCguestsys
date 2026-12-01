import importlib.util
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.database import Base, create_db_engine, create_session_factory
from app.models import AccessEvent, Person, PersonStatus

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "seed_demo.py"


def load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_demo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module via sys.modules
    spec.loader.exec_module(module)
    return module


def test_seed_creates_consistent_demo_data(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'demo.db'}")
    Base.metadata.create_all(engine)
    seed_demo = load_seed_module()

    with create_session_factory(engine)() as db:
        people, events = seed_demo.seed(db)
        assert db.scalar(select(func.count(Person.id))) == people == len(seed_demo.PEOPLE)
        assert db.scalar(select(func.count(AccessEvent.id))) == events

        inside = {p.full_name for p in db.scalars(select(Person).where(Person.is_inside))}
        assert inside == {"Priya Raman", "Tomás Herrera", "Daniel Okafor", "Clara Jensen"}

        guest = db.scalar(select(Person).where(Person.full_name == "Clara Jensen"))
        assert guest.member_id.startswith("G-") and guest.valid_until is not None
        pending = db.scalar(select(Person).where(Person.status == PersonStatus.PENDING))
        assert pending.full_name == "Hanna Virtanen"
        denied = db.scalars(select(AccessEvent).where(AccessEvent.granted.is_(False))).all()
        assert all(event.reason for event in denied)


def test_seed_in_traditional_chinese_tells_the_same_story(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'demo-zh.db'}")
    Base.metadata.create_all(engine)
    seed_demo = load_seed_module()

    with create_session_factory(engine)() as db:
        seed_demo.seed(db, "zh-Hant")
        inside = {p.full_name for p in db.scalars(select(Person).where(Person.is_inside))}
        assert inside == {"林怡君", "黃冠宇", "陳志明", "王雅雯"}
        codes = {e.reason_code for e in db.scalars(select(AccessEvent)) if not e.granted}
        assert codes == {"disabled", "pending", "expired"}

    keys = [[d.key for d in data] for data in seed_demo.DATASETS.values()]
    assert keys[0] == keys[1]
