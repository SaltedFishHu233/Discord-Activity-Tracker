import unittest
from datetime import date, datetime, timedelta, timezone
from activity_recorder.scoring import (
    TZ, Completion, Score, activity_date, current_streak, latest_due_week,
    longest_streak, ranked, weekly_scores, week_start
)

MON = date(2026, 12, 14)


class CalendarTests(unittest.TestCase):
    def test_cutoff(self):
        self.assertEqual(activity_date(datetime(2026, 12, 14, 3, 59, tzinfo=TZ)), MON - timedelta(days=1))
        self.assertEqual(activity_date(datetime(2026, 12, 14, 4, tzinfo=TZ)), MON)

    def test_utc_conversion(self):
        self.assertEqual(activity_date(datetime(2026, 12, 14, 9, tzinfo=timezone.utc)), MON)
        self.assertEqual(activity_date(datetime(2026, 7, 6, 8, tzinfo=timezone.utc)), date(2026, 7, 6))

    def test_naive_rejected(self):
        with self.assertRaises(ValueError):
            activity_date(datetime(2026, 12, 14, 4))

    def test_dst(self):
        for day in (date(2026, 3, 8), date(2026, 11, 1)):
            self.assertEqual(activity_date(datetime.combine(day, datetime.min.time(), TZ)), day - timedelta(days=1))
            self.assertEqual(activity_date(datetime(day.year, day.month, day.day, 4, tzinfo=TZ)), day)

    def test_week_due_boundary(self):
        self.assertEqual(latest_due_week(datetime(2026, 12, 21, 3, 59, 59, tzinfo=TZ)), MON - timedelta(days=7))
        self.assertEqual(latest_due_week(datetime(2026, 12, 21, 4, tzinfo=TZ)), MON)
        self.assertEqual(week_start(date(2026, 12, 20)), MON)


class ScoringTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(longest_streak([]), 0)
        self.assertEqual(current_streak([], MON), 0)
        self.assertEqual(weekly_scores([], MON), [])

    def test_duplicates_unsorted(self):
        self.assertEqual(longest_streak([MON + timedelta(days=2), MON, MON, MON + timedelta(days=1)]), 3)

    def test_missing_day_and_current_grace(self):
        dates = {MON, MON + timedelta(days=1), MON + timedelta(days=3)}
        self.assertEqual(longest_streak(dates), 2)
        self.assertEqual(current_streak(dates, MON + timedelta(days=4)), 1)
        self.assertEqual(current_streak(dates, MON + timedelta(days=5)), 0)

    def test_streak_crosses_week_boundary(self):
        dates = {MON + timedelta(days=i) for i in range(-3, 2)}
        self.assertEqual(current_streak(dates, MON + timedelta(days=1)), 5)
        self.assertEqual(longest_streak(dates), 5)

    def test_week_scoring_and_old_name(self):
        rows = [Completion("1", "Alice", MON + timedelta(days=i)) for i in [-1, 0, 1, 2, 4, 5, 6, 7]]
        rows.append(Completion("1", "New Alice", MON + timedelta(days=6)))
        rows += [Completion("2", "Bob", MON + timedelta(days=i)) for i in range(5)]
        scores = {s.user_id: s for s in weekly_scores(rows, MON)}
        self.assertEqual((scores["1"].accumulated, scores["1"].streak), (6, 3))
        self.assertEqual((scores["2"].accumulated, scores["2"].streak), (5, 5))
        self.assertEqual(ranked(scores.values(), "accumulated")[0][1].user_id, "1")
        self.assertEqual(ranked(scores.values(), "streak")[0][1].user_id, "2")

    def test_latest_name_and_same_display_name(self):
        rows = [Completion("1", "Old", MON), Completion("1", "Same", MON + timedelta(days=2)), Completion("2", "Same", MON)]
        scores = weekly_scores(rows, MON)
        self.assertEqual(len(scores), 2)
        self.assertTrue(all(s.display_name == "Same" for s in scores))

    def test_competition_ties(self):
        scores = [Score("1", "Z", 7, 7), Score("2", "A", 7, 7), Score("3", "B", 6, 3)]
        self.assertEqual([(r, s.user_id) for r, s in ranked(scores, "accumulated")], [(1, "2"), (1, "1"), (3, "3")])
        self.assertEqual([r for r, _ in ranked(scores, "streak")], [1, 1, 3])

    def test_week_scores_never_exceed_seven(self):
        rows = [Completion("1", "Alice", MON + timedelta(days=i)) for i in range(-30, 30)]
        self.assertEqual(weekly_scores(rows, MON), [Score("1", "Alice", 7, 7)])
