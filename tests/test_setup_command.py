"""Exercise setup and activity callbacks with mocked Discord interactions."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from bot import build_bot
from activity_recorder.registry import Registry


class SetupCommandTests(unittest.IsolatedAsyncioTestCase):
    def make_interaction(self, guild, channel, can_send=True):
        return SimpleNamespace(
            guild_id=guild, channel_id=channel,
            channel=MagicMock(spec=discord.TextChannel),
            app_permissions=discord.Permissions(view_channel=True, send_messages=can_send),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            user=SimpleNamespace(id=9, display_name="Alice"),
            created_at=datetime.now(timezone.utc)
        )

    async def test_setup_infers_both_ids_then_records(self):
        with tempfile.TemporaryDirectory() as temp:
            bot = build_bot(Path(temp))
            registry = Registry(temp)
            registry.initialize()
            setup = bot.tree.get_command("setup").callback
            completed = bot.tree.get_command("completed").callback
            interaction = self.make_interaction(111, 222)
            await completed(interaction)
            self.assertIn("not configured", interaction.followup.send.call_args.args[0])
            await setup(interaction)
            self.assertEqual(registry.channel_for(111), 222)
            await completed(interaction)
            self.assertEqual(len(registry.storage(111).personal_dates("9")), 1)
            second = self.make_interaction(333, 444)
            await setup(second)
            self.assertEqual(registry.channel_for(333), 444)
            self.assertEqual(registry.storage(333).personal_dates("9"), set())

    async def test_missing_channel_permissions_do_not_configure(self):
        with tempfile.TemporaryDirectory() as temp:
            bot = build_bot(Path(temp))
            registry = Registry(temp)
            registry.initialize()
            interaction = self.make_interaction(111, 222, can_send=False)
            await bot.tree.get_command("setup").callback(interaction)
            self.assertIsNone(registry.channel_for(111))
            self.assertIn("permissions", interaction.response.send_message.call_args.args[0])
