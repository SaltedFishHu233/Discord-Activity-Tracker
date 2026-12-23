"""Check the Chinese aliases share records and render bilingual messages."""
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from activity_recorder.registry import Registry
from activity_recorder.scoring import Score
from bot import build_bot, bilingual_report_pages


class BilingualTests(unittest.IsolatedAsyncioTestCase):
    async def test_aliases_share_one_daily_record(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = Registry(temp)
            registry.initialize()
            bot = build_bot(Path(temp))
            interaction = SimpleNamespace(
                guild_id=111, channel_id=222,
                channel=MagicMock(spec=discord.TextChannel),
                app_permissions=discord.Permissions(view_channel=True, send_messages=True),
                response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
                created_at=datetime.now(timezone.utc),
                user=SimpleNamespace(id=9, display_name="小明"),
            )
            await bot.tree.get_command("初始化").callback(interaction)
            self.assertEqual(registry.channel_for(111), 222)
            await bot.tree.get_command("打卡").callback(interaction)
            self.assertIn("打卡成功", interaction.followup.send.call_args.args[0])
            await bot.tree.get_command("completed").callback(interaction)
            self.assertIn("already recorded", interaction.followup.send.call_args.args[0])
            self.assertEqual(len(registry.storage(111).personal_dates("9")), 1)
            await bot.tree.get_command("统计").callback(interaction)
            self.assertIn("个人打卡统计", interaction.followup.send.call_args.args[0])
            await bot.tree.get_command("排行榜").callback(interaction)
            self.assertIn("Current Week Leaderboard", interaction.followup.send.call_args.args[0])
            await bot.tree.get_command("周报").callback(interaction)
            self.assertIn("每周活动报告", interaction.followup.send.call_args.args[0])
            await bot.tree.get_command("撤销").callback(interaction)
            self.assertEqual(registry.storage(111).personal_dates("9"), set())

    def test_bilingual_report_ties_and_no_duplicate_language_entries(self):
        scores = [Score("1", "小明", 7, 7), Score("2", "Alice", 7, 7)]
        output = "\n".join(bilingual_report_pages(scores, date(2026, 12, 14)))
        self.assertIn("每周活动报告 | Weekly Activity Report", output)
        self.assertIn("**1.** 小明", output)
        self.assertIn("**1.** Alice", output)
        self.assertEqual(output.count("小明"), 2)  # Once in each of two rankings.
        self.assertIn("Total completed days:** 14", output)

    def test_bilingual_empty_and_pagination(self):
        empty = bilingual_report_pages([], date(2026, 12, 14))
        self.assertIn("暂无打卡记录", empty[0])
        self.assertIn("No completions recorded.", empty[0])
        scores = [Score(str(i), "成员😀" * 30 + str(i), 7, 7) for i in range(200)]
        pages = bilingual_report_pages(scores, date(2026, 12, 14))
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(p.encode("utf-16-le")) // 2 <= 1900 for p in pages))
