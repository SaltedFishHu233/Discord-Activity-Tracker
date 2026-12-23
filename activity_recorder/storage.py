"""Persistent single-server SQLite store."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3

from .scoring import Completion, activity_date


class Storage:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self, guild_id: int):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS completions (
                    user_id TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    activity_date TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, activity_date)
                );
                CREATE INDEX IF NOT EXISTS completion_dates
                    ON completions(activity_date);
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sent_reports (
                    week_start TEXT PRIMARY KEY,
                    sent_at TEXT NOT NULL
                );
            """)
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('guild_id', ?)", (str(guild_id),))
            actual = conn.execute("SELECT value FROM settings WHERE key='guild_id'").fetchone()[0]
            if actual != str(guild_id):
                raise ValueError("Database belongs to another Discord server. Use a separate DATABASE_PATH.")

    def record(self, user_id: str, name: str, now: datetime) -> bool:
        day = activity_date(now)
        with self.connection() as conn:
            result = conn.execute("""
                INSERT OR IGNORE INTO completions VALUES (?, ?, ?, ?)
            """, (str(user_id), name, day.isoformat(), now.astimezone(timezone.utc).isoformat()))
            return result.rowcount == 1

    def undo(self, user_id: str, day: date) -> bool:
        with self.connection() as conn:
            return conn.execute(
                "DELETE FROM completions WHERE user_id=? AND activity_date=?",
                (str(user_id), day.isoformat())
            ).rowcount == 1

    def personal_dates(self, user_id: str) -> set[date]:
        with self.connection() as conn:
            rows = conn.execute("SELECT activity_date FROM completions WHERE user_id=?", (str(user_id),))
            return {date.fromisoformat(row[0]) for row in rows}

    def records(self, start: date, end: date) -> list[Completion]:
        with self.connection() as conn:
            return [
                Completion(user_id, name, date.fromisoformat(day))
                for user_id, name, day in conn.execute("""
                    SELECT user_id, display_name, activity_date FROM completions
                    WHERE activity_date >= ? AND activity_date < ?
                """, (start.isoformat(), end.isoformat()))
            ]

    def initialize_schedule(self, baseline: date):
        # First startup does not post a report for a week before installation.
        with self.connection() as conn:
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('schedule_baseline', ?)", (baseline.isoformat(),))

    def report_due(self, week: date) -> bool:
        with self.connection() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key='schedule_baseline'").fetchone()
            if row is None:
                raise RuntimeError("Schedule is not initialized")
            sent = conn.execute("SELECT 1 FROM sent_reports WHERE week_start=?", (week.isoformat(),)).fetchone()
            return week.isoformat() > row[0] and not sent

    def mark_report_sent(self, week: date):
        with self.connection() as conn:
            conn.execute("INSERT OR IGNORE INTO sent_reports VALUES (?, ?)", (
                week.isoformat(), datetime.now(timezone.utc).isoformat()
            ))
