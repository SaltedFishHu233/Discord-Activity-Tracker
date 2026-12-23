import unittest
from datetime import date
from activity_recorder.reporting import report_pages, safe_name, split_lines
from activity_recorder.scoring import Score


class ReportingTests(unittest.TestCase):
    def test_ordinary_report(self):
        pages = report_pages([Score("1", "Alice", 7, 7), Score("2", "Bob", 6, 3)], date(2026, 12, 14))
        output = "\n".join(pages)
        self.assertIn("Alice — 7/7 days", output)
        self.assertIn("Bob — 3 days", output)
        self.assertIn("Total completed days:** 13", output)

    def test_empty_report(self):
        self.assertIn("No completions recorded", report_pages([], date(2026, 12, 14))[0])

    def test_markup_and_mentions(self):
        cleaned = safe_name("**oops**\n@everyone")
        self.assertNotIn("\n", cleaned)
        self.assertNotIn("@everyone", cleaned)
        self.assertIn(r"\*\*oops", cleaned)

    def test_pagination(self):
        scores = [Score(str(i), f"Member {i} " + "😀" * 30, 7, 7) for i in range(300)]
        pages = report_pages(scores, date(2026, 12, 14))
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(p.encode("utf-16-le")) // 2 <= 1900 for p in pages))
        self.assertIn("**Participants:** 300", pages[-1])

    def test_split_preserves_lines(self):
        self.assertEqual(split_lines(["abc", "def", "ghi"], 7), ["abc\ndef", "ghi"])
