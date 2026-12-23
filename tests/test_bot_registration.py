"""No network or token required."""
import tempfile
import unittest
from pathlib import Path

from bot import build_bot


class BotRegistrationTests(unittest.TestCase):
    def test_global_guild_only_commands_and_admin_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            bot = build_bot(Path(temp))
            commands = {c.name: c for c in bot.tree.get_commands()}
            self.assertEqual(set(commands), {"setup", "completed", "undo", "stats", "leaderboard", "report", "初始化", "打卡", "撤销", "统计", "排行榜", "周报", "track-voice", "remove-track-voice", "voice-threshold", "voice-channels", "添加语音追踪", "移除语音追踪", "语音打卡时长", "语音频道"})
            self.assertTrue(all(c.guild_only for c in commands.values()))
            for name in ("setup", "report", "初始化", "周报", "track-voice", "remove-track-voice", "voice-threshold", "添加语音追踪", "移除语音追踪", "语音打卡时长"):
                self.assertTrue(commands[name].default_permissions.administrator)
                self.assertTrue(commands[name].checks)
