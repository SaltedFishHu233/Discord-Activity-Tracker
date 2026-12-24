"""Discord gateway entry point. Run with python bot.py."""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

from activity_recorder.scoring import (
    activity_date, current_streak, latest_due_week, longest_streak, ranked, weekly_scores, week_start
)
from activity_recorder.registry import Registry
from activity_recorder.voice import VoiceTracker, VoiceStore, format_duration
from activity_recorder.reporting import safe_name, split_lines

log = logging.getLogger("activity_recorder")


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing environment variable: {name}")
    return value


def bilingual_report_pages(scores, start, preview=False, voice_times=None):
    """One bilingual report, with each ranked participant listed only once."""
    end = start + timedelta(days=6)
    title = "本周排行榜 | Current Week Leaderboard" if preview else "每周活动报告 | Weekly Activity Report"
    lines = [
        f"**{title}**",
        f"{start:%Y-%m-%d} – {end:%Y-%m-%d} • 多伦多时间 04:00 截止 | Toronto time, 4 AM cutoff",
    ]
    for heading, metric in [
        ("🏆 累计打卡天数 | Most accumulated days", "accumulated"),
        ("🔥 最长连续打卡 | Longest consecutive streak", "streak"),
    ]:
        lines += ["", f"**{heading}**"]
        if not scores:
            lines.append("暂无打卡记录。| No completions recorded.")
        for rank, score in ranked(scores, metric):
            value = getattr(score, metric)
            suffix = f"{value}/7 天 (days)" if metric == "accumulated" else f"{value} 天 (days)"
            lines.append(f"**{rank}.** {safe_name(score.display_name)} — {suffix}")
    lines += [
        "",
        f"**打卡人数 | Completion participants:** {len(scores)}",
        f"**累计打卡天数 | Total completed days:** {sum(s.accumulated for s in scores)}",
    ]
    if voice_times is not None:
        lines += ["", "**🎙️ 本周累计语音练习时长 | Total voice practice time this week**"]
        prior, rank = None, 0
        for index, (_, name, micros) in enumerate(voice_times, 1):
            # Display and rank by whole seconds so equal displayed times tie.
            seconds = micros // 1_000_000
            if seconds != prior:
                rank = index
            prior = seconds
            lines.append(f"**{rank}.** {safe_name(name)} — {format_duration(micros)}")
        if not voice_times:
            lines.append("暂无语音练习记录。| No voice practice recorded.")
    return split_lines(lines)


def build_bot(data_dir, legacy_guild_id=None):
    registry = Registry(data_dir)
    tracker = VoiceTracker(registry)
    voice_lock = asyncio.Lock()
    voice_online = False
    mentions = discord.AllowedMentions.none()

    class ActivityBot(discord.Client):
        def __init__(self):
            intents = discord.Intents.default()
            intents.voice_states = True
            super().__init__(intents=intents, allowed_mentions=mentions)
            self.tree = app_commands.CommandTree(self)

        async def setup_hook(self):
            await asyncio.to_thread(registry.initialize)
            for guild_id, _ in await asyncio.to_thread(registry.servers):
                await asyncio.to_thread(tracker.load, guild_id)
            synced = await self.tree.sync()
            log.info("Synced %s global commands", len(synced))
            if legacy_guild_id is not None:
                # Optional one-time removal of commands registered by v1.
                old_guild = discord.Object(id=legacy_guild_id)
                self.tree.clear_commands(guild=old_guild)
                await self.tree.sync(guild=old_guild)
                log.info("Removed legacy guild commands for %s", legacy_guild_id)
            scheduler.start()

        async def on_ready(self):
            await resume_voice()
            log.info("Connected as %s in %s servers", self.user, len(self.guilds))

        async def on_resumed(self):
            await resume_voice()

        async def on_disconnect(self):
            nonlocal voice_online
            voice_online = False
            async with voice_lock:
                tracker.discard()

        async def on_guild_unavailable(self, guild):
            async with voice_lock:
                tracker.discard(guild.id)

        async def on_guild_available(self, guild):
            async with voice_lock:
                if voice_online:
                    await seed_guild(guild, datetime.now(timezone.utc))

        async def on_guild_remove(self, guild):
            async with voice_lock:
                tracker.discard(guild.id)

        async def on_guild_join(self, guild):
            async with voice_lock:
                if voice_online:
                    await seed_guild(guild, datetime.now(timezone.utc))

        async def on_voice_state_update(self, member, before, after):
            if member.bot or not voice_online:
                return
            # Mute/unmute and other changes do not start another interval.
            before_id = before.channel.id if before.channel else None
            after_id = after.channel.id if after.channel else None
            observed = datetime.now(timezone.utc)
            async with voice_lock:
                if voice_online and member.guild.id in tracker.tracked:
                    key = (member.guild.id, str(member.id))
                    if before_id == after_id and (key in tracker.sessions or after_id not in tracker.tracked[member.guild.id]):
                        return
                    # Process the event's actual destination, not a later cached state.
                    await asyncio.to_thread(tracker.transition, member.guild.id, member.id,
                                            member.display_name, after_id, observed)

        async def on_guild_channel_delete(self, channel):
            async with voice_lock:
                if channel.id in tracker.tracked.get(channel.guild.id, set()):
                    await asyncio.to_thread(tracker.remove, channel.guild.id, channel.id,
                                            datetime.now(timezone.utc))

        async def close(self):
            nonlocal voice_online
            # Let an in-progress checkpoint finish before shutting down.
            scheduler.stop()
            async with voice_lock:
                if voice_online:
                    await asyncio.to_thread(tracker.flush, datetime.now(timezone.utc))
                voice_online = False
                tracker.discard()
            scheduler.cancel()
            await super().close()

    bot = ActivityBot()

    async def seed_guild(guild, now):
        if guild.unavailable:
            return
        for channel_id in tracker.tracked.get(guild.id, set()):
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.VoiceChannel):
                continue
            # Voice members are normally cached with the non-privileged
            # voice_states intent. Fetch any missing members to exclude bots.
            for uid in list(channel.voice_states):
                member = guild.get_member(uid)
                if member is None:
                    try:
                        member = await guild.fetch_member(uid)
                    except discord.HTTPException:
                        continue
                if member.bot:
                    continue
                if uid not in channel.voice_states:
                    continue
                key = (guild.id, str(uid))
                if key not in tracker.sessions:
                    await asyncio.to_thread(tracker.transition, guild.id, uid, member.display_name,
                                            channel_id, max(now, datetime.now(timezone.utc)))

    async def resume_voice():
        nonlocal voice_online
        async with voice_lock:
            if not voice_online:
                tracker.discard()
                voice_online = True
            for guild in bot.guilds:
                await seed_guild(guild, datetime.now(timezone.utc))

    async def flush_voice(guild_id=None, now=None):
        async with voice_lock:
            if voice_online:
                await asyncio.to_thread(tracker.flush, now or datetime.now(timezone.utc), guild_id)

    async def pages_for(db, start, preview=False):
        end = start + timedelta(days=7)
        records = await asyncio.to_thread(db.records, start, end)
        voice_times = await asyncio.to_thread(VoiceStore(db).week_times, start, end)
        return bilingual_report_pages(weekly_scores(records, start), start, preview, voice_times)

    async def send_private(interaction, pages):
        for page in pages:
            await interaction.followup.send(page, ephemeral=True, allowed_mentions=mentions)

    async def get_db(interaction):
        if interaction.guild_id is None:
            await interaction.followup.send("请在服务器中使用此命令。\nUse this command in a server.", ephemeral=True)
            return None
        configured = await asyncio.to_thread(registry.channel_for, interaction.guild_id)
        if configured is None:
            await interaction.followup.send(
                "此服务器尚未初始化，请管理员在报告频道使用 /初始化 或 /setup。\n"
                "This server is not configured. Ask an administrator to run /setup in the report channel.",
                ephemeral=True
            )
            return None
        return registry.storage(interaction.guild_id)

    @bot.tree.command(name="setup", description="Set weekly report channel (admin) | 设置每周报告频道（管理员）")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def setup(interaction: discord.Interaction):
        if interaction.guild_id is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("请在普通文字频道中使用 /初始化 或 /setup。\nRun /setup in a normal server text channel.", ephemeral=True)
            return
        if not (interaction.app_permissions.view_channel and interaction.app_permissions.send_messages):
            await interaction.response.send_message(
                "初始化前，机器人需要在此频道拥有查看频道和发送消息的权限。\n"
                "I need View Channel and Send Messages permissions here before setup.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with voice_lock:
            await asyncio.to_thread(registry.configure, interaction.guild_id, interaction.channel_id,
                                    datetime.now(timezone.utc))
            await asyncio.to_thread(tracker.load, interaction.guild_id)
        await interaction.followup.send(
            f"✅ 初始化成功！每周一多伦多时间凌晨 4 点将在 <#{interaction.channel_id}> 发布报告。已有打卡记录将保留。\n"
            f"Setup complete! Weekly reports will be sent to <#{interaction.channel_id}> "
            "every Monday at 4 AM Toronto time. Existing activity records are preserved.",
            ephemeral=True
        )

    @bot.tree.command(name="completed", description="Record today's activity | 记录今日打卡")
    @app_commands.guild_only()
    async def completed(interaction: discord.Interaction):
        now = interaction.created_at
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        added = await asyncio.to_thread(db.record, str(interaction.user.id), interaction.user.display_name, now)
        day = activity_date(now)
        dates = await asyncio.to_thread(db.personal_dates, str(interaction.user.id))
        today = activity_date(datetime.now(timezone.utc))
        msg = "✅ 打卡成功！ | Activity recorded!" if added else "今日已打卡。 | You have already recorded this activity day."
        await interaction.followup.send(
            f"{msg} ({day:%Y-%m-%d})\n当前连续打卡 | Current streak: **{current_streak(dates, today)}** 天 (days).",
            ephemeral=True
        )

    @bot.tree.command(name="undo", description="Remove today's completion | 撤销今日打卡")
    @app_commands.guild_only()
    async def undo(interaction: discord.Interaction):
        day = activity_date(interaction.created_at)
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        async with voice_lock:
            if voice_online:
                await asyncio.to_thread(tracker.flush, datetime.now(timezone.utc), interaction.guild_id)
            removed = await asyncio.to_thread(VoiceStore(db).undo, str(interaction.user.id), day)
        await interaction.followup.send(
            f"已撤销 {day:%Y-%m-%d} 的打卡。 | Completion removed for {day:%b %d}." if removed else "今日尚未打卡。 | You have no completion for this activity day.",
            ephemeral=True
        )

    @bot.tree.command(name="stats", description="View your personal statistics | 查看个人打卡统计")
    @app_commands.guild_only()
    async def stats(interaction: discord.Interaction):
        today = activity_date(interaction.created_at)
        start = week_start(today)
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        await flush_voice(interaction.guild_id)
        dates = await asyncio.to_thread(db.personal_dates, str(interaction.user.id))
        voice = VoiceStore(db)
        daily = await asyncio.to_thread(voice.personal_time, str(interaction.user.id), today, today + timedelta(days=1))
        weekly = await asyncio.to_thread(voice.personal_time, str(interaction.user.id), start, start + timedelta(days=7))
        lifetime = await asyncio.to_thread(voice.personal_time, str(interaction.user.id))
        threshold = await asyncio.to_thread(voice.threshold)
        week = {d for d in dates if start <= d <= today}
        status = "已打卡 | Recorded ✅" if today in dates else "尚未打卡 | Not recorded yet"
        await interaction.followup.send(
            f"**个人打卡统计 | Your Activity Statistics**\n"
            f"打卡日期 | Activity day: {today:%Y-%m-%d} — {status}\n"
            f"本周累计 | Completed this week: **{len(week)}/7**\n"
            f"本周最长连续打卡 | Longest streak this week: **{longest_streak(week)}** 天 (days)\n"
            f"当前连续打卡 | Current ongoing streak: **{current_streak(dates, today)}** 天 (days)\n"
            f"历史累计 | All-time completed days: **{len(dates)}**\n"
            f"历史最长连续打卡 | Personal best streak: **{longest_streak(dates)}** 天 (days)\n"
            f"今日语音时长 | Voice today: **{format_duration(daily)}**\n"
            f"本周语音时长 | Voice this week: **{format_duration(weekly)}**\n"
            f"累计语音时长 | Lifetime voice: **{format_duration(lifetime)}**\n"
            f"自动打卡门槛 | Auto-completion threshold: **{threshold} min**",
            ephemeral=True
        )

    @bot.tree.command(name="leaderboard", description="Preview this week's rankings | 查看本周排行榜")
    @app_commands.guild_only()
    async def leaderboard(interaction: discord.Interaction):
        start = week_start(activity_date(interaction.created_at))
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        await flush_voice(interaction.guild_id)
        await send_private(interaction, await pages_for(db, start, preview=True))

    @bot.tree.command(name="report", description="Preview last week's report (admin) | 查看上周报告（管理员）")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def report(interaction: discord.Interaction):
        start = latest_due_week(interaction.created_at)
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        await flush_voice(interaction.guild_id)
        await send_private(interaction, await pages_for(db, start))

    @bot.tree.command(name="track-voice", description="Track a practice voice channel | 添加语音练习频道")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(channel="Voice channel to track | 选择语音频道")
    async def track_voice(interaction: discord.Interaction, channel: discord.VoiceChannel):
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        if channel.guild.id != interaction.guild_id or not channel.guild.me or not channel.permissions_for(channel.guild.me).view_channel:
            await interaction.followup.send("无法访问此频道。 | The bot must be able to view this server's voice channel.", ephemeral=True)
            return
        async with voice_lock:
            changed = await asyncio.to_thread(tracker.track, interaction.guild_id, channel.id)
            if voice_online:
                await seed_guild(channel.guild, datetime.now(timezone.utc))
        message = "已添加语音练习频道。 | Voice practice channel added." if changed else "此频道已在追踪列表中。 | Channel already tracked."
        await interaction.followup.send(f"{message} <#{channel.id}>", ephemeral=True)

    @bot.tree.command(name="remove-track-voice", description="Stop tracking a voice channel | 移除语音练习频道")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(channel="Voice channel to remove | 选择语音频道")
    async def remove_track_voice(interaction: discord.Interaction, channel: discord.VoiceChannel):
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        if channel.guild.id != interaction.guild_id:
            await interaction.followup.send("请选择本服务器的频道。 | Choose a channel in this server.", ephemeral=True)
            return
        async with voice_lock:
            removed = await asyncio.to_thread(tracker.remove, interaction.guild_id, channel.id, datetime.now(timezone.utc))
        message = "已移除，历史时长保留。 | Tracking removed; past time is preserved." if removed else "该频道未设置追踪。 | Channel was not tracked."
        await interaction.followup.send(f"{message} <#{channel.id}>", ephemeral=True)

    @bot.tree.command(name="voice-threshold", description="Set daily voice auto-completion minutes | 设置自动打卡时长")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(minutes="Daily minutes: 1–1440 | 每日分钟数")
    async def voice_threshold(interaction: discord.Interaction, minutes: app_commands.Range[int, 1, 1440]):
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        async with voice_lock:
            now = datetime.now(timezone.utc)
            if voice_online:
                await asyncio.to_thread(tracker.flush, now, interaction.guild_id)
            await asyncio.to_thread(VoiceStore(db).set_threshold, minutes, now)
        await interaction.followup.send(f"已设置 | Threshold set: **{minutes}** 分钟 / minutes per activity day.", ephemeral=True)

    @bot.tree.command(name="voice-channels", description="View tracked voice channels and threshold | 查看语音追踪设置")
    @app_commands.guild_only()
    async def voice_channels(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        db = await get_db(interaction)
        if db is None:
            return
        store = VoiceStore(db)
        channels = await asyncio.to_thread(store.channels)
        threshold = await asyncio.to_thread(store.threshold)
        lines = [f"**语音练习设置 | Voice practice settings**",
                 f"每日自动打卡门槛 | Daily auto-completion: **{threshold} min**"]
        lines.extend(f"• <#{channel_id}>" for channel_id in sorted(channels))
        if not channels:
            lines.append("未设置语音练习频道。 | No tracked voice channels.")
        await send_private(interaction, split_lines(lines))

    @bot.tree.command(name="添加语音追踪", description="添加语音练习频道 | Track a voice channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def track_voice_cn(interaction: discord.Interaction, channel: discord.VoiceChannel):
        await track_voice.callback(interaction, channel)

    @bot.tree.command(name="移除语音追踪", description="移除语音练习频道 | Remove voice tracking")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def remove_voice_cn(interaction: discord.Interaction, channel: discord.VoiceChannel):
        await remove_track_voice.callback(interaction, channel)

    @bot.tree.command(name="语音打卡时长", description="设置自动打卡时长 | Set daily voice threshold")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def voice_threshold_cn(interaction: discord.Interaction, minutes: app_commands.Range[int, 1, 1440]):
        await voice_threshold.callback(interaction, minutes)

    @bot.tree.command(name="语音频道", description="查看语音追踪设置 | List tracked channels")
    @app_commands.guild_only()
    async def voice_channels_cn(interaction: discord.Interaction):
        await voice_channels.callback(interaction)

    # Chinese aliases delegate to the same callbacks, not separate storage.
    # Runtime permission checks are repeated on each administrative alias.
    @bot.tree.command(name="初始化", description="设置每周报告频道（管理员） | Set report channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_cn(interaction: discord.Interaction):
        await setup.callback(interaction)

    @bot.tree.command(name="打卡", description="记录今日打卡 | Record today's activity")
    @app_commands.guild_only()
    async def completed_cn(interaction: discord.Interaction):
        await completed.callback(interaction)

    @bot.tree.command(name="撤销", description="撤销今日打卡 | Undo today's completion")
    @app_commands.guild_only()
    async def undo_cn(interaction: discord.Interaction):
        await undo.callback(interaction)

    @bot.tree.command(name="统计", description="查看个人打卡统计 | View personal statistics")
    @app_commands.guild_only()
    async def stats_cn(interaction: discord.Interaction):
        await stats.callback(interaction)

    @bot.tree.command(name="排行榜", description="查看本周排行榜 | View weekly leaderboard")
    @app_commands.guild_only()
    async def leaderboard_cn(interaction: discord.Interaction):
        await leaderboard.callback(interaction)

    @bot.tree.command(name="周报", description="查看上周报告（管理员） | Preview last week's report")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def report_cn(interaction: discord.Interaction):
        await report.callback(interaction)

    @bot.tree.command(name="help", description="Show all commands | 查看所有机器人命令")
    @app_commands.guild_only()
    async def help_command(interaction: discord.Interaction):
        # Help is available even before the server is configured.
        await interaction.response.defer(ephemeral=True, thinking=True)
        lines = [
            "**📖 命令帮助 | Activity Recorder Help**",
            "中英文命令功能相同，可任选其一。 | English and Chinese commands are interchangeable.",
            "",
            "**👤 所有成员 | Member commands**",
            "`/help` · `/帮助` — 查看命令 | Show this guide",
            "`/completed` · `/打卡` — 今日手动打卡 | Record today's activity",
            "`/undo` · `/撤销` — 撤销今日打卡（保留语音时长） | Undo today's completion (keep voice time)",
            "`/stats` · `/统计` — 个人打卡及语音时长 | Personal completion and voice statistics",
            "`/leaderboard` · `/排行榜` — 本周三项排名 | Current weekly rankings: days, streak and voice time",
            "`/voice-channels` · `/语音频道` — 查看追踪频道及门槛 | View tracked channels and threshold",
            "",
            "**⚙️ 仅管理员 | Administrator commands**",
            "`/setup` · `/初始化` — 将当前文字频道设为周报频道 | Set current text channel as the report channel",
            "`/report` · `/周报` — 查看上周报告 | Preview last week's report",
            "`/track-voice channel:` · `/添加语音追踪 channel:` — 添加练习语音频道 | Add a practice voice channel",
            "`/remove-track-voice channel:` · `/移除语音追踪 channel:` — 移除追踪频道，保留历史 | Remove tracking, keep history",
            "`/voice-threshold minutes:` · `/语音打卡时长 minutes:` — 设置每日自动打卡分钟数 | Set daily auto-completion minutes",
            "",
            "每日凌晨 4 点截止，每周一凌晨 4 点发布报告（多伦多时间）。",
            "Daily cutoff and Monday report: 4 AM Toronto time. Default voice threshold: 30 min (configurable).",
        ]
        await send_private(interaction, split_lines(lines))

    @bot.tree.command(name="帮助", description="查看所有机器人命令 | Show all commands")
    @app_commands.guild_only()
    async def help_cn(interaction: discord.Interaction):
        await help_command.callback(interaction)

    @bot.tree.error
    async def command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            message = "此命令仅限服务器管理员使用。\nYou need Administrator permission to use this command."
        else:
            log.error("Slash command error: %s", error, exc_info=error)
            message = "发生错误，请重试或联系服务器管理员。\nSomething went wrong. Please try again or contact a server administrator."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    @tasks.loop(seconds=15)
    async def scheduler():
        # Calendar-based scheduling avoids daylight-saving drift and catches
        # up the latest completed week if the bot was offline at the cutoff.
        if not bot.is_ready():
            return
        # Checkpoint voice intervals before calculating the just-finished week.
        cutoff_now = datetime.now(timezone.utc)
        try:
            await flush_voice(now=cutoff_now)
        except Exception:
            log.exception("Voice checkpoint failed; report deferred until next checkpoint.")
            return
        start = latest_due_week(cutoff_now)
        try:
            servers = await asyncio.to_thread(registry.servers)
        except Exception:
            log.exception("Could not read server registry; retrying.")
            return
        for guild_id, channel_id in servers:
            if bot.get_guild(guild_id) is None:
                continue  # Do not send reports for servers the bot has left.
            try:
                db = registry.storage(guild_id)
                if not await asyncio.to_thread(db.report_due, start):
                    continue
                channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
                if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild_id:
                    raise ValueError("Configured report channel is not in the expected server.")
                for page in await pages_for(db, start):
                    await channel.send(page, allowed_mentions=mentions)
                await asyncio.to_thread(db.mark_report_sent, start)
                log.info("Published report for guild %s, week %s", guild_id, start)
            except Exception:
                log.exception("Report failed for guild %s; will retry.", guild_id)


    @scheduler.before_loop
    async def before_scheduler():
        await bot.wait_until_ready()

    return bot


def main():
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = required("DISCORD_TOKEN")
    legacy = os.getenv("LEGACY_GUILD_ID", "").strip()
    if legacy and (not legacy.isdecimal() or not 0 < int(legacy) < 2**64):
        raise SystemExit("LEGACY_GUILD_ID must be a numeric Discord server ID if set.")
    bot = build_bot(os.getenv("DATA_DIR", "data"), int(legacy) if legacy else None)
    bot.run(token)


if __name__ == "__main__":
    main()
