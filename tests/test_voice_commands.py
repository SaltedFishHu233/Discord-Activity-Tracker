import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from activity_recorder.registry import Registry
from activity_recorder.voice import VoiceStore, MINUTE
from bot import build_bot


class VoiceCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_setup_track_join_and_remove(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = Registry(temp)
            registry.initialize()
            bot = build_bot(Path(temp))
            channel = MagicMock(spec=discord.VoiceChannel)
            guild = SimpleNamespace(id=111, me=object(), unavailable=False,
                                    get_channel=lambda _: channel)
            channel.guild = guild
            channel.id = 777
            channel.voice_states = {}
            channel.permissions_for.return_value = discord.Permissions(view_channel=True)
            now = datetime(2026, 12, 23, 15, tzinfo=timezone.utc)
            interaction = SimpleNamespace(
                guild_id=111, channel_id=222, channel=MagicMock(spec=discord.TextChannel),
                app_permissions=discord.Permissions(view_channel=True, send_messages=True),
                response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
                created_at=now, user=SimpleNamespace(id=9, display_name="Alice"),
            )
            with patch("bot.datetime", wraps=datetime) as clock:
                clock.now.return_value = now
                await bot.tree.get_command("setup").callback(interaction)
                await bot.on_ready()
                await bot.tree.get_command("track-voice").callback(interaction, channel)
                store = VoiceStore(registry.storage(111))
                self.assertEqual(store.channels(), {777})
                await bot.tree.get_command("voice-threshold").callback(interaction, 30)
                member = SimpleNamespace(id=9, guild=guild, display_name="Alice", bot=False)
                await bot.on_voice_state_update(member, SimpleNamespace(channel=None), SimpleNamespace(channel=channel))
                # A bot in the same channel must be ignored.
                robot = SimpleNamespace(id=99, guild=guild, display_name="Robot", bot=True)
                await bot.on_voice_state_update(robot, SimpleNamespace(channel=None), SimpleNamespace(channel=channel))
                clock.now.return_value = now + timedelta(minutes=30)
                await bot.tree.get_command("stats").callback(interaction)
                self.assertEqual(store.personal_time(9), 30*MINUTE)
                self.assertEqual(store.personal_time(99), 0)
                self.assertEqual(len(registry.storage(111).personal_dates("9")), 1)
                self.assertIn("Voice today: **0h 30m", interaction.followup.send.call_args.args[0])
                await bot.tree.get_command("remove-track-voice").callback(interaction, channel)
                self.assertEqual(store.channels(), set())
                clock.now.return_value = now + timedelta(minutes=40)
                await bot.tree.get_command("stats").callback(interaction)
                self.assertEqual(store.personal_time(9), 30*MINUTE)
