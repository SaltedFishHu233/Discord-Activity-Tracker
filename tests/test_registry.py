import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from activity_recorder.registry import Registry
from activity_recorder.scoring import TZ, latest_due_week


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry = Registry(Path(self.temp.name))
        self.registry.initialize()
        self.now = datetime(2026, 12, 23, 9, tzinfo=TZ)

    def test_setup_persists_and_can_change_channel(self):
        self.assertIsNone(self.registry.channel_for(111))
        self.registry.configure(111, 222, self.now)
        self.assertEqual(self.registry.channel_for(111), 222)
        self.registry.storage(111).record("9", "Alice", self.now)
        self.registry.configure(111, 333, self.now)
        self.assertEqual(self.registry.channel_for(111), 333)
        self.assertEqual(len(self.registry.storage(111).personal_dates("9")), 1)
        reopened = Registry(self.temp.name)
        reopened.initialize()
        self.assertEqual(reopened.servers(), [(111, 333)])

    def test_isolation_same_user_two_servers(self):
        self.registry.configure(111, 222, self.now)
        self.registry.configure(333, 444, self.now)
        a, b = self.registry.storage(111), self.registry.storage(333)
        self.assertTrue(a.record("9", "Alice", self.now))
        self.assertEqual(b.personal_dates("9"), set())
        self.assertTrue(b.record("9", "Alice", self.now))
        self.assertTrue(a.undo("9", self.now.date()))
        self.assertEqual(len(b.personal_dates("9")), 1)

    def test_independent_reporting_and_reconfiguration(self):
        self.registry.configure(111, 222, self.now)
        self.registry.configure(333, 444, self.now)
        due = latest_due_week(self.now + timedelta(days=7))
        a, b = self.registry.storage(111), self.registry.storage(333)
        self.assertTrue(a.report_due(due))
        self.assertTrue(b.report_due(due))
        a.mark_report_sent(due)
        self.assertFalse(a.report_due(due))
        self.assertTrue(b.report_due(due))
        self.registry.configure(333, 555, self.now + timedelta(days=7))
        self.assertTrue(b.report_due(due))

    def test_invalid_guild(self):
        with self.assertRaises(ValueError):
            self.registry.storage(-1)
