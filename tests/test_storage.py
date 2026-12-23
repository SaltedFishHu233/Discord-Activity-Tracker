import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from activity_recorder.scoring import TZ
from activity_recorder.storage import Storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "nested" / "test.db"
        self.db = Storage(self.path)
        self.db.initialize(123)
        self.now = datetime(2026, 12, 14, 9, tzinfo=TZ)

    def test_duplicate_and_persistence(self):
        self.assertTrue(self.db.record("1", "Alice", self.now))
        self.assertFalse(self.db.record("1", "Alice", self.now + timedelta(hours=2)))
        self.assertTrue(self.db.record("2", "Alice", self.now))
        reopened = Storage(self.path)
        reopened.initialize(123)
        self.assertEqual(reopened.personal_dates("1"), {self.now.date()})
        self.assertEqual(len(reopened.records(self.now.date(), self.now.date() + timedelta(days=1))), 2)

    def test_undo_and_resubmit(self):
        self.assertFalse(self.db.undo("1", self.now.date()))
        self.db.record("1", "Alice", self.now)
        self.assertTrue(self.db.undo("1", self.now.date()))
        self.assertFalse(self.db.undo("1", self.now.date()))
        self.assertTrue(self.db.record("1", "Alice", self.now))

    def test_activity_boundary(self):
        self.db.record("1", "Alice", self.now.replace(hour=3, minute=59))
        self.db.record("1", "Alice", self.now.replace(hour=4))
        self.assertEqual(self.db.personal_dates("1"), {self.now.date(), self.now.date() - timedelta(days=1)})

    def test_report_schedule_persists(self):
        baseline = date(2026, 12, 7)
        next_week = baseline + timedelta(days=7)
        self.db.initialize_schedule(baseline)
        self.assertFalse(self.db.report_due(baseline))
        self.assertTrue(self.db.report_due(next_week))
        self.db.mark_report_sent(next_week)
        reopened = Storage(self.path)
        reopened.initialize(123)
        reopened.initialize_schedule(next_week + timedelta(days=7))
        self.assertFalse(reopened.report_due(next_week))
        self.assertTrue(reopened.report_due(next_week + timedelta(days=7)))

    def test_wrong_guild_rejected(self):
        with self.assertRaises(ValueError):
            self.db.initialize(999)

    def test_date_query_excludes_end(self):
        self.db.record("1", "Alice", self.now)
        self.db.record("1", "Alice", self.now + timedelta(days=1))
        rows = self.db.records(self.now.date(), self.now.date() + timedelta(days=1))
        self.assertEqual(len(rows), 1)
