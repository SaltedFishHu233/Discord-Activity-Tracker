import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

from activity_recorder.registry import Registry
from activity_recorder.scoring import TZ
from activity_recorder.voice import VoiceTracker, VoiceStore, day_slices, MINUTE
from bot import bilingual_report_pages


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry = Registry(self.temp.name)
        self.registry.initialize()
        self.now = datetime(2026, 12, 23, 10, tzinfo=TZ).astimezone(timezone.utc)
        self.registry.configure(11, 100, self.now)
        self.registry.configure(22, 200, self.now)
        self.tracker = VoiceTracker(self.registry)
        self.tracker.load(11)
        self.tracker.load(22)
        self.tracker.track(11, 101)
        self.tracker.track(11, 102)
        self.tracker.track(22, 201)
        self.db = self.registry.storage(11)
        self.store = VoiceStore(self.db)
        self.day = self.now.astimezone(TZ).date()

    def time(self, minutes):
        return self.now + timedelta(minutes=minutes)

    def test_combined_channels_and_no_double_count(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.flush(self.time(10))
        self.tracker.transition(11, 1, "Alice", 102, self.time(15))
        self.tracker.flush(self.time(29))
        self.assertEqual(self.store.personal_time(1), 29 * MINUTE)
        self.assertEqual(self.db.personal_dates("1"), set())
        self.tracker.flush(self.time(30))
        self.assertEqual(self.db.personal_dates("1"), {self.day})
        self.tracker.transition(11, 1, "Alice", None, self.time(45))
        self.tracker.flush(self.time(60))
        self.assertEqual(self.store.personal_time(1), 45 * MINUTE)
        self.assertEqual(len(self.db.personal_dates("1")), 1)

    def test_multiple_visits_and_untracked_channel(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.transition(11, 1, "Alice", 999, self.time(10))
        self.tracker.transition(11, 1, "Alice", 102, self.time(20))
        self.tracker.transition(11, 1, "Alice", None, self.time(45))
        self.assertEqual(self.store.personal_time(1), 35 * MINUTE)
        self.assertEqual(self.db.personal_dates("1"), {self.day})

    def test_threshold_and_manual_completion_share_one_record(self):
        self.db.record("1", "Alice", self.now)
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.flush(self.time(60))
        self.assertEqual(len(self.db.records(self.day, self.day + timedelta(days=1))), 1)
        self.assertTrue(self.store.undo(1, self.day))
        self.tracker.flush(self.time(65))
        self.assertEqual(self.db.personal_dates("1"), set())
        self.assertEqual(self.store.personal_time(1), 65 * MINUTE)
        self.assertTrue(self.db.record("1", "Alice", self.time(66)))

    def test_remove_channel_stops_time_but_preserves_history(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.transition(11, 2, "Bob", 102, self.now)
        self.assertTrue(self.tracker.remove(11, 101, self.time(10)))
        self.tracker.flush(self.time(40))
        self.assertEqual(self.store.personal_time(1), 10 * MINUTE)
        self.assertEqual(self.store.personal_time(2), 40 * MINUTE)
        self.assertEqual(self.store.channels(), {102})

    def test_server_threshold_and_history_isolated(self):
        store2 = VoiceStore(self.registry.storage(22))
        self.store.set_threshold(15, self.now)
        self.assertEqual(store2.threshold(), 30)
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.transition(22, 1, "Alice", 201, self.now)
        self.tracker.flush(self.time(15))
        self.assertEqual(self.db.personal_dates("1"), {self.day})
        self.assertEqual(self.registry.storage(22).personal_dates("1"), set())
        self.tracker.flush(self.time(30))
        self.assertEqual(store2.personal_time(1), 30 * MINUTE)

    def test_threshold_reduction_applies_today_not_earlier_days(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.transition(11, 1, "Alice", None, self.time(20))
        self.store.set_threshold(15, self.time(21))
        self.assertEqual(self.db.personal_dates("1"), {self.day})
        self.store.set_threshold(60, self.time(22))
        self.assertEqual(self.db.personal_dates("1"), {self.day})

    def test_split_at_four_and_auto_complete_both_days(self):
        start = datetime(2026, 12, 24, 3, 30, tzinfo=TZ).astimezone(timezone.utc)
        self.tracker.transition(11, 1, "Alice", 101, start)
        self.tracker.flush(start + timedelta(hours=1))
        self.assertEqual(self.store.personal_time(1, date(2026,12,23), date(2026,12,24)), 30*MINUTE)
        self.assertEqual(self.store.personal_time(1, date(2026,12,24), date(2026,12,25)), 30*MINUTE)
        self.assertEqual(self.db.personal_dates("1"), {date(2026,12,23), date(2026,12,24)})

    def test_dst_uses_elapsed_time(self):
        for start_day, end_day, hours in [(date(2026,3,7), date(2026,3,8), 23),
                                           (date(2026,10,31), date(2026,11,1), 25)]:
            start = datetime(start_day.year, start_day.month, start_day.day, 4, tzinfo=TZ)
            end = datetime(end_day.year, end_day.month, end_day.day, 4, tzinfo=TZ)
            slices = list(day_slices(start, end))
            self.assertEqual(slices[0][:2], (start_day, hours*60*MINUTE))
            self.assertEqual(len(slices), 1)

    def test_restart_preserves_checkpoints_and_excludes_downtime(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.flush(self.time(10))
        self.tracker.discard()
        tracker = VoiceTracker(self.registry)
        tracker.load(11)
        tracker.transition(11, 1, "Alice", 101, self.time(60))
        tracker.flush(self.time(70))
        self.assertEqual(self.store.personal_time(1), 20 * MINUTE)
        self.assertEqual(self.store.channels(), {101,102})

    def test_weekly_time_ranking_includes_under_threshold(self):
        self.tracker.transition(11, 1, "Alice", 101, self.now)
        self.tracker.transition(11, 2, "Bob", 102, self.time(5))
        self.tracker.flush(self.time(10))
        times = self.store.week_times(self.day, self.day + timedelta(days=1))
        self.assertEqual([(uid, use) for uid, _, use in times], [("1",10*MINUTE), ("2",5*MINUTE)])
        self.assertEqual(self.db.records(self.day, self.day + timedelta(days=1)), [])
        report = "\n".join(bilingual_report_pages([], self.day, voice_times=times))
        self.assertIn("Total voice practice time this week", report)
        self.assertIn("**1.** Alice — 0h 10m 00s", report)
        self.assertIn("**2.** Bob — 0h 05m 00s", report)
        self.assertIn("No completions recorded", report)

    def test_week_excludes_next_week(self):
        self.store.add_interval(1, "Alice", self.now, self.time(10))
        self.store.add_interval(1, "Alice", self.now + timedelta(days=7), self.time(20) + timedelta(days=7))
        self.assertEqual(self.store.week_times(self.day, self.day + timedelta(days=7))[0][2], 10*MINUTE)
