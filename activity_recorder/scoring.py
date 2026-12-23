"""Calendar-day scoring, independent of Discord and the database."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Toronto")
CUTOFF = time(4)
DAY = timedelta(days=1)


def activity_date(now: datetime) -> date:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("An aware datetime is required")
    local = now.astimezone(TZ)
    return local.date() - DAY if local.time() < CUTOFF else local.date()


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def longest_streak(days) -> int:
    best = run = 0
    previous = None
    for day in sorted(set(days)):
        run = run + 1 if previous is not None and day - previous == DAY else 1
        best = max(best, run)
        previous = day
    return best


def current_streak(days, today: date) -> int:
    dates = set(days)
    # Today's streak is not lost until the activity day ends.
    day = today if today in dates else today - DAY
    run = 0
    while day in dates:
        run += 1
        day -= DAY
    return run


@dataclass(frozen=True)
class Completion:
    user_id: str
    display_name: str
    day: date


@dataclass(frozen=True)
class Score:
    user_id: str
    display_name: str
    accumulated: int
    streak: int


def weekly_scores(records, start: date) -> list[Score]:
    end = start + 7 * DAY
    groups = {}
    for row in records:
        if start <= row.day < end:
            groups.setdefault(row.user_id, []).append(row)
    result = []
    for user_id, rows in groups.items():
        days = {row.day for row in rows}
        latest = max(rows, key=lambda row: row.day)
        result.append(Score(user_id, latest.display_name, len(days), longest_streak(days)))
    return result


def ranked(scores, metric: str) -> list[tuple[int, Score]]:
    if metric not in {"accumulated", "streak"}:
        raise ValueError("Invalid ranking metric")
    ordered = sorted(scores, key=lambda s: (-getattr(s, metric), s.display_name.casefold(), s.user_id))
    result = []
    prior = None
    rank = 0
    for index, score in enumerate(ordered, 1):
        value = getattr(score, metric)
        if value != prior:
            rank = index
        result.append((rank, score))
        prior = value
    return result


def latest_due_week(now: datetime) -> date:
    """Start date of the latest fully completed Monday–Sunday activity week."""
    return week_start(activity_date(now)) - 7 * DAY
