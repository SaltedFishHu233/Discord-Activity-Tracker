"""Voice presence tracking without connecting to voice or recording audio."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from .scoring import TZ, CUTOFF, activity_date

US = timedelta(microseconds=1)
MINUTE = 60_000_000
DEFAULT_MINUTES = 30


def day_slices(start, end):
    """Split an observed interval at local 4 AM cutoffs, using elapsed UTC time."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("Aware times required")
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    while start < end:
        day = activity_date(start)
        boundary = datetime.combine(day + timedelta(days=1), CUTOFF, TZ).astimezone(timezone.utc)
        stop = min(boundary, end)
        yield day, (stop - start) // US, stop
        start = stop


def format_duration(micros):
    seconds = max(0, micros // 1_000_000)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s"


class VoiceStore:
    """Voice settings, per-day accumulated duration and auto-completions."""
    def __init__(self, db):
        self.db = db

    def initialize(self):
        with self.db.connection() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS tracked_voice_channels (
                    channel_id TEXT PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS voice_totals (
                    user_id TEXT NOT NULL,
                    activity_date TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    microseconds INTEGER NOT NULL CHECK(microseconds >= 0),
                    PRIMARY KEY(user_id, activity_date)
                );
                CREATE INDEX IF NOT EXISTS voice_dates ON voice_totals(activity_date);
                CREATE TABLE IF NOT EXISTS voice_suppressed (
                    user_id TEXT NOT NULL,
                    activity_date TEXT NOT NULL,
                    PRIMARY KEY(user_id, activity_date)
                );
            """)

    def channels(self):
        with self.db.connection() as conn:
            return {int(row[0]) for row in conn.execute("SELECT channel_id FROM tracked_voice_channels")}

    def track(self, channel_id):
        with self.db.connection() as conn:
            return conn.execute("INSERT OR IGNORE INTO tracked_voice_channels VALUES (?)",
                                (str(channel_id),)).rowcount == 1

    def remove(self, channel_id):
        with self.db.connection() as conn:
            return conn.execute("DELETE FROM tracked_voice_channels WHERE channel_id=?",
                                (str(channel_id),)).rowcount == 1

    @staticmethod
    def _threshold(conn):
        row = conn.execute("SELECT value FROM settings WHERE key='voice_threshold_minutes'").fetchone()
        return int(row[0]) if row else DEFAULT_MINUTES

    def threshold(self):
        with self.db.connection() as conn:
            return self._threshold(conn)

    @staticmethod
    def _award(conn, day, now, minutes, user_id=None):
        # Each completed day remains a single row even if recorded manually.
        conn.execute("""
            INSERT OR IGNORE INTO completions (user_id, display_name, activity_date, completed_at)
            SELECT v.user_id, v.display_name, v.activity_date, ?
            FROM voice_totals v
            WHERE v.activity_date=? AND v.microseconds>=?
              AND (? IS NULL OR v.user_id=?)
              AND NOT EXISTS (SELECT 1 FROM voice_suppressed s
                  WHERE s.user_id=v.user_id AND s.activity_date=v.activity_date)
        """, (now.astimezone(timezone.utc).isoformat(), day.isoformat(), minutes * MINUTE, user_id, user_id))

    def set_threshold(self, minutes, now):
        if not isinstance(minutes, int) or not 1 <= minutes <= 1440:
            raise ValueError("Threshold must be 1–1440 minutes")
        with self.db.connection() as conn:
            conn.execute("INSERT OR REPLACE INTO settings VALUES ('voice_threshold_minutes', ?)", (str(minutes),))
            # Lowering the threshold can qualify existing records for today.
            # Raising it does not revoke completions that were already earned.
            self._award(conn, activity_date(now), now, minutes)

    def add_interval(self, user_id, name, start, end):
        with self.db.connection() as conn:
            minutes = self._threshold(conn)
            touched = set()
            for day, micros, stop in day_slices(start, end):
                if not micros:
                    continue
                conn.execute("""
                    INSERT INTO voice_totals VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id, activity_date) DO UPDATE SET
                        microseconds=voice_totals.microseconds+excluded.microseconds,
                        display_name=excluded.display_name
                """, (str(user_id), day.isoformat(), name, micros))
                touched.add((day, stop))
            for day, stop in sorted(touched):
                self._award(conn, day, stop, minutes, str(user_id))

    def undo(self, user_id, day):
        """Undo today's completion and prevent automatic re-award for that day."""
        with self.db.connection() as conn:
            removed = conn.execute("DELETE FROM completions WHERE user_id=? AND activity_date=?",
                                   (str(user_id), day.isoformat())).rowcount == 1
            if removed:
                conn.execute("INSERT OR IGNORE INTO voice_suppressed VALUES (?, ?)",
                             (str(user_id), day.isoformat()))
            return removed

    def personal_time(self, user_id, start=None, end=None):
        sql = "SELECT COALESCE(SUM(microseconds),0) FROM voice_totals WHERE user_id=?"
        args = [str(user_id)]
        if start is not None:
            sql += " AND activity_date>=?"
            args.append(start.isoformat())
        if end is not None:
            sql += " AND activity_date<?"
            args.append(end.isoformat())
        with self.db.connection() as conn:
            return conn.execute(sql, args).fetchone()[0]

    def week_times(self, start, end):
        with self.db.connection() as conn:
            rows = conn.execute("""
                SELECT user_id, display_name, activity_date, microseconds FROM voice_totals
                WHERE activity_date>=? AND activity_date<? ORDER BY activity_date
            """, (start.isoformat(), end.isoformat()))
            totals = {}
            for user, name, _, duration in rows:
                totals[user] = (name, totals.get(user, ("", 0))[1] + duration)
        return sorted([(uid, name, micros) for uid, (name, micros) in totals.items()],
                      key=lambda row: (-row[2], row[1].casefold(), row[0]))


@dataclass
class Session:
    channel_id: int
    name: str
    checkpoint: datetime


class VoiceTracker:
    """One open interval per (guild, user); callers serialize these operations."""
    def __init__(self, registry):
        self.registry = registry
        self.tracked = {}
        self.sessions = {}

    def store(self, guild_id):
        return VoiceStore(self.registry.storage(guild_id))

    def load(self, guild_id):
        store = self.store(guild_id)
        store.initialize()
        self.tracked[guild_id] = store.channels()

    def _save(self, guild_id, user_id, session, now):
        if now > session.checkpoint:
            self.store(guild_id).add_interval(user_id, session.name, session.checkpoint, now)
            session.checkpoint = now

    def transition(self, guild_id, user_id, name, channel_id, now):
        key = (guild_id, str(user_id))
        active = self.sessions.get(key)
        if active is not None:
            self._save(guild_id, key[1], active, now)
        if channel_id in self.tracked.get(guild_id, set()):
            if active is not None:
                # Do not go backward on an out-of-order event.
                now = max(now, active.checkpoint)
            self.sessions[key] = Session(channel_id, name, now)
        else:
            self.sessions.pop(key, None)

    def flush(self, now, guild_id=None):
        for (gid, uid), session in list(self.sessions.items()):
            if guild_id is None or gid == guild_id:
                self._save(gid, uid, session, now)

    def track(self, guild_id, channel_id):
        if guild_id not in self.tracked:
            self.load(guild_id)
        added = self.store(guild_id).track(channel_id)
        self.tracked[guild_id].add(channel_id)
        return added

    def remove(self, guild_id, channel_id, now):
        if guild_id not in self.tracked:
            self.load(guild_id)
        # Finish currently observed intervals in this channel, but leave all
        # other tracked channels and all past totals untouched.
        for (gid, uid), session in list(self.sessions.items()):
            if gid == guild_id and session.channel_id == channel_id:
                self._save(gid, uid, session, now)
                self.sessions.pop((gid, uid))
        removed = self.store(guild_id).remove(channel_id)
        self.tracked[guild_id].discard(channel_id)
        return removed

    def discard(self, guild_id=None):
        """Never guess time spent during an unobserved gateway outage."""
        if guild_id is None:
            self.sessions.clear()
        else:
            for key in list(self.sessions):
                if key[0] == guild_id:
                    self.sessions.pop(key)
