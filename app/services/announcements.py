"""Announcements: notes from the mentors to every student, or to some subteams' students.

Students see them in the app (and get a notification); mentors write and remove them in the admin
panel. Unlike messages, they are not private: viewers can read them too.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Account, Announcement, Person
from app.schemas import AnnouncementIn, AnnouncementOut
from app.services.errors import NotFoundError

# How many the app and the admin panel show.
SHOWN = 50


class Announcements:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def create(self, data: AnnouncementIn, account: Account) -> AnnouncementOut:
        row = Announcement(
            body=data.body,
            subteams=",".join(team.value for team in data.subteams),
            account_id=account.id,
            author_name=account.display_name or account.username,
        )
        self.db.add(row)
        self.db.commit()
        return AnnouncementOut.model_validate(row)

    def delete(self, announcement_id: int) -> None:
        row = self.db.get(Announcement, announcement_id)
        if row is None:
            raise NotFoundError("That announcement is gone.", "announcement_not_found")
        self.db.delete(row)
        self.db.commit()

    def latest(self, limit: int = SHOWN) -> list[AnnouncementOut]:
        rows = self.db.scalars(
            select(Announcement).order_by(Announcement.created_at.desc()).limit(limit)
        )
        return [AnnouncementOut.model_validate(row) for row in rows]

    def for_student(self, person: Person, limit: int = SHOWN) -> list[AnnouncementOut]:
        """The newest announcements for every team or the student's own, newest first."""
        found = []
        rows = self.db.scalars(select(Announcement).order_by(Announcement.created_at.desc()))
        for row in rows:
            teams = [value for value in row.subteams.split(",") if value]
            if not teams or (person.subteam is not None and person.subteam.value in teams):
                found.append(AnnouncementOut.model_validate(row))
                if len(found) >= limit:
                    break
        return found
