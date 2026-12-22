"""Everything in the system as spreadsheet files (CSV) in one ZIP.

For reports, for the school, and as a readable backup. Admins download it from the System
page; one is also saved automatically every morning (FC_AUTO_EXPORT_DAYS keeps that many) in
FC_EXPORT_DIR. Times are local workshop time (FC_TIMEZONE). The CSV files start with a UTF-8
byte-order mark so Excel opens Chinese names correctly.

Face photos and embeddings are not included: they stay in the database.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.models import (
    AccessEvent,
    CardKind,
    LateNight,
    MemberCard,
    Person,
    PersonType,
    PointAdjustment,
    TeamDay,
    UnknownFace,
    utcnow,
)
from app.services.attendance import Attendance
from app.services.learning import SOURCE as LEARNED
from app.services.ledger import Points, TeamLedger, day_points

ARCHIVE_NAME = re.compile(r"^fcguestsys-\d{4}-\d{2}-\d{2}\.zip$")
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> object:
    """Spreadsheets run cells that start like a formula; a leading ' keeps them text."""
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return "" if value is None else value


def _csv(header: list[str], rows: list[list[object]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return ("﻿" + buffer.getvalue()).encode("utf-8")


class DataExport:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _local(self, moment: datetime | None) -> str:
        if moment is None:
            return ""
        return moment.replace(tzinfo=UTC).astimezone(self.settings.tz).strftime("%Y-%m-%d %H:%M:%S")

    def _today(self, now: datetime) -> date:
        return now.replace(tzinfo=UTC).astimezone(self.settings.tz).date()

    def filename(self, now: datetime | None = None) -> str:
        now = now or utcnow()
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        return f"fcguestsys-export-{local:%Y-%m-%d-%H%M}.zip"

    # ------------------------------------------------------------------ build
    def build(self, now: datetime | None = None) -> bytes:
        now = now or utcnow()
        today = self._today(now)
        season = self.settings.season_start_date(today)
        people = list(
            self.db.scalars(
                select(Person).options(selectinload(Person.samples)).order_by(Person.full_name)
            )
        )
        files = {
            "people.csv": self._people(people),
            "access_log.csv": self._access_log(),
            "attendance_by_day.csv": self._attendance(season, today, now),
            "hours.csv": self._hours(now),
            "points.csv": self._points(now),
            "point_awards.csv": self._awards(),
            "team_days.csv": self._team_days(),
            "late_nights.csv": self._late_nights(),
            "member_cards.csv": self._member_cards(),
            "unregistered_faces.csv": self._unregistered(),
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("README.txt", self._readme(now, season, files))
            for name, data in files.items():
                archive.writestr(name, data)
        return buffer.getvalue()

    def _readme(self, now: datetime, season: date, files: dict[str, bytes]) -> str:
        # Rows end in CRLF; minus the header row.
        counts = {name: data.count(b"\n") - 1 for name, data in files.items()}
        lines = [
            f"{self.settings.app_name} - data export",
            f"Made {self._local(now)} ({self.settings.timezone}). Season counted from {season}.",
            "Times are local workshop time. Open the CSV files in Excel, Numbers or Google Sheets.",
            "Face photos are not included.",
            "",
            "people.csv             Everyone registered: team members and guests",
            "access_log.csv         Every entry, exit and refusal, oldest first",
            "attendance_by_day.csv  This season: who was in on which day, when, and the points",
            "hours.csv              Hours per team member: today, this week, this season",
            "points.csv             Points leaderboard for the season",
            "point_awards.csv       Points mentors awarded or deducted by hand",
            "team_days.csv          Days marked as team days",
            "late_nights.csv        People still signed in after midnight",
            "member_cards.csv       Member cards, and who wants which physical card at what fee",
            "unregistered_faces.csv Faces the kiosk saved but nobody registered (no photos)",
            "",
            *[f"{name}: {rows} rows" for name, rows in counts.items()],
        ]
        return "\r\n".join(lines) + "\r\n"

    def _people(self, people: list[Person]) -> bytes:
        rows = [
            [
                p.id,
                p.member_id,
                p.full_name,
                "team member" if p.person_type == PersonType.USER else "guest",
                p.role,
                p.subteam,
                p.status,
                p.job_title,
                p.department,
                p.host_name,
                p.visit_purpose,
                self._local(p.valid_until),
                "yes" if p.is_inside else "no",
                self._local(p.last_seen_at),
                self._local(p.created_at),
                p.sample_count,
                sum(1 for sample in p.samples if sample.source == LEARNED),
            ]
            for p in people
        ]
        header = [
            "id", "member_id", "name", "type", "role", "subteam", "status", "position",
            "class_or_organisation", "visiting", "visit_purpose", "pass_valid_until",
            "inside_now", "last_seen", "registered", "face_photos", "of_them_learned_at_kiosk",
        ]  # fmt: skip
        return _csv(header, rows)

    def _access_log(self) -> bytes:
        events = self.db.scalars(
            select(AccessEvent).order_by(AccessEvent.created_at, AccessEvent.id)
        )
        rows = [
            [
                self._local(e.created_at),
                e.person_name,
                e.person_id,
                e.person_type,
                "entry" if e.direction == "in" else "exit",
                "yes" if e.granted else "no",
                e.reason_code,
                e.reason,
                e.similarity,
                e.source,
                e.camera,
            ]
            for e in events
        ]
        header = [
            "time", "name", "person_id", "type", "direction", "granted", "reason_code", "reason",
            "match", "source", "camera",
        ]  # fmt: skip
        return _csv(header, rows)

    def _attendance(self, season: date, today: date, now: datetime) -> bytes:
        ledger = TeamLedger(self.db, self.settings, season, today, now)
        rows = []
        for person in sorted(ledger.members(), key=lambda p: p.full_name):
            for day, record in sorted(ledger.records[person.id].items()):
                if record.seconds <= 0 and not record.auto_signed_out:
                    continue
                points = sum(day_points(record, day in ledger.team_days))
                rows.append(
                    [
                        day.isoformat(),
                        person.full_name,
                        person.member_id,
                        person.subteam,
                        self._local(record.first_in),
                        "still in" if record.still_inside else self._local(record.last_out),
                        round(record.seconds / 60),
                        points,
                        ledger.team_days.get(day, ""),
                        "yes" if (person.id, day) in ledger.late else "",
                        "yes" if record.auto_signed_out else "",
                    ]
                )
        header = [
            "date", "name", "member_id", "subteam", "first_in", "last_out", "minutes", "points",
            "team_day", "late_night", "did_not_sign_out",
        ]  # fmt: skip
        return _csv(header, rows)

    def _hours(self, now: datetime) -> bytes:
        report = Attendance(self.db, self.settings).report(now)
        rows = [
            [
                r.full_name,
                r.member_id,
                r.role,
                r.subteam,
                round(r.today / 3600, 2),
                round(r.week / 3600, 2),
                round(r.season / 3600, 2),
                r.days,
            ]
            for r in report.items
        ]
        header = ["name", "member_id", "role", "subteam", "today_h", "week_h", "season_h", "days"]
        return _csv(header, rows)

    def _points(self, now: datetime) -> bytes:
        report = Points(self.db, self.settings).report("season", now)
        rows = [
            [
                r.rank,
                r.full_name,
                r.member_id,
                r.subteam,
                r.days,
                r.hours,
                r.attendance,
                r.team_days,
                r.penalties,
                r.adjustments,
                r.total,
            ]
            for r in report.items
        ]
        header = [
            "rank", "name", "member_id", "subteam", "days", "hours", "attendance_points",
            "team_day_points", "no_sign_out_points", "awarded_points", "total",
        ]  # fmt: skip
        return _csv(header, rows)

    def _awards(self) -> bytes:
        rows = [
            [
                self._local(a.created_at),
                a.person.full_name if a.person else "",
                a.points,
                a.reason,
                a.awarded_by,
            ]
            for a in self.db.scalars(select(PointAdjustment).order_by(PointAdjustment.created_at))
        ]
        return _csv(["time", "name", "points", "reason", "by"], rows)

    def _team_days(self) -> bytes:
        rows = [
            [d.day.isoformat(), d.title]
            for d in self.db.scalars(select(TeamDay).order_by(TeamDay.day))
        ]
        return _csv(["date", "title"], rows)

    def _late_nights(self) -> bytes:
        rows = [
            [n.night.isoformat(), n.person_name, self._local(n.entered_at), self._local(n.noted_at)]
            for n in self.db.scalars(
                select(LateNight).order_by(LateNight.night, LateNight.person_name)
            )
        ]
        return _csv(["night_of", "name", "came_in", "still_in_at"], rows)

    def _member_cards(self) -> bytes:
        rows = []
        cards = self.db.execute(
            select(MemberCard, Person, CardKind)
            .join(Person, Person.id == MemberCard.person_id)
            .outerjoin(CardKind, CardKind.id == MemberCard.physical_kind_id)
            .order_by(Person.full_name, Person.id)
        )
        for card, person, kind in cards:
            wanted = kind is not None and card.physical_state is not None
            rows.append(
                [
                    person.full_name,
                    person.member_id,
                    person.subteam,
                    person.card_id,
                    json.loads(card.data).get("nickname"),
                    "yes" if card.hidden else "no",
                    kind.name_en if wanted else "",
                    kind.fee if wanted else "",
                    card.physical_state if wanted else "not needed",
                    self._local(card.physical_at) if wanted else "",
                    self._local(card.updated_at),
                ]
            )
        header = [
            "name", "member_id", "subteam", "card_id", "nickname", "taken_down", "physical_card",
            "fee_ntd", "physical_state", "state_since", "card_updated",
        ]  # fmt: skip
        return _csv(header, rows)

    def _unregistered(self) -> bytes:
        faces = self.db.scalars(
            select(UnknownFace).options(selectinload(UnknownFace.samples)).order_by(UnknownFace.id)
        )
        rows = [
            [
                f.id,
                self._local(f.first_seen_at),
                self._local(f.last_seen_at),
                f.sightings,
                f.sample_count,
            ]
            for f in faces
        ]
        return _csv(["id", "first_seen", "last_seen", "sightings", "photos_saved"], rows)

    # -------------------------------------------------------- automatic exports
    @property
    def folder(self) -> Path:
        return Path(self.settings.export_dir)

    def archives(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        return sorted(
            (p for p in self.folder.iterdir() if ARCHIVE_NAME.match(p.name)), reverse=True
        )

    def archive(self, name: str) -> Path | None:
        if not ARCHIVE_NAME.match(name):
            return None
        path = self.folder / name
        return path if path.is_file() else None

    def auto_export(self, now: datetime | None = None) -> Path | None:
        """Once a day, after the night's automatic sign-outs: save an export, drop old ones."""
        days = self.settings.auto_export_days
        if days <= 0:
            return None
        now = now or utcnow()
        local = now.replace(tzinfo=UTC).astimezone(self.settings.tz)
        if local.time() < self.settings.auto_sign_out_time:
            return None
        target = self.folder / f"fcguestsys-{local:%Y-%m-%d}.zip"
        if target.exists():
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        partial.write_bytes(self.build(now))
        partial.replace(target)
        for old in self.archives()[days:]:
            old.unlink(missing_ok=True)
        return target
