"""Persistent per-server channel configuration and isolated activity stores."""
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
import sqlite3

from .scoring import latest_due_week
from .storage import Storage


class Registry:
    def __init__(self, data_dir):
        self.root = Path(data_dir)

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.root / "servers.db", timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS servers (
                    guild_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL
                )
            """)

    def storage(self, guild_id: int):
        if not isinstance(guild_id, int) or not 0 < guild_id < 2**64:
            raise ValueError("Invalid guild ID")
        return Storage(self.root / "guilds" / str(guild_id) / "activity.db")

    def configure(self, guild_id: int, channel_id: int, now: datetime):
        if not isinstance(channel_id, int) or not 0 < channel_id < 2**64:
            raise ValueError("Invalid channel ID")
        db = self.storage(guild_id)
        db.initialize(guild_id)
        db.initialize_schedule(latest_due_week(now))
        with self.connection() as conn:
            conn.execute("""
                INSERT INTO servers (guild_id, channel_id) VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id
            """, (str(guild_id), str(channel_id)))

    def channel_for(self, guild_id: int) -> int | None:
        with self.connection() as conn:
            row = conn.execute("SELECT channel_id FROM servers WHERE guild_id=?", (str(guild_id),)).fetchone()
            return int(row[0]) if row else None

    def servers(self) -> list[tuple[int, int]]:
        with self.connection() as conn:
            return [(int(g), int(c)) for g, c in conn.execute("SELECT guild_id, channel_id FROM servers")]
