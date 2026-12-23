# Discord Weekly Activity Recorder + Voice Practice | 每周打卡与语音练习机器人

A multi-server Discord habit tracker. One bot process can serve multiple servers, each with independent activity history and a report channel. Python 3.11+, discord.py, and SQLite. No dashboard, privileged intents, or external database needed.

## What it does | 功能介绍

| English command | 中文命令 | Behaviour / 功能 |
| --- | --- | --- |
| `/setup` | `/初始化` | Admin: configure this server and text channel. / 管理员设置报告频道。 |
| `/completed` | `/打卡` | Record one completion for the current activity day. / 今日打卡。 |
| `/undo` | `/撤销` | Remove your own completion for today. / 撤销今日打卡。 |
| `/stats` | `/统计` | Show private weekly and lifetime statistics. / 查看个人每周及历史统计。 |
| `/leaderboard` | `/排行榜` | Privately preview the current week. / 查看本周排行榜。 |
| `/report` | `/周报` | Admin: privately preview the last finished week. / 管理员查看上周报告。 |
| `/track-voice channel:` | `/添加语音追踪` | Admin: add one practice voice channel. / 添加语音练习频道。 |
| `/remove-track-voice channel:` | `/移除语音追踪` | Admin: stop tracking one channel; keep past time. / 移除语音练习频道并保留历史。 |
| `/voice-threshold minutes:` | `/语音打卡时长` | Admin: configure required daily voice minutes. / 设置每日自动打卡分钟数。 |
| `/voice-channels` | `/语音频道` | Show practice channels and threshold. / 查看语音练习设置。 |

Both command names are always available, regardless of Discord language settings. English and Chinese commands share the same data, so using both /completed and /打卡 on the same activity day never gives extra credit. Responses, command descriptions and scheduled report headings are shown in Simplified Chinese and English together. Reports list each participant only once. No language setting is required.

所有中英文命令均可同时使用，无需更改 Discord 语言设置。中英文命令共享同一套打卡记录，重复使用不会重复计分。所有命令回复、命令说明及每周报告均为中英双语，排行榜不会重复列出参与者。

Every Monday at 4 AM Toronto time, the bot automatically posts the completed week's report in the configured channel. Each server receives its first report at the first cutoff after /setup; no retroactive report is sent for a newly configured server.

Example:

    每周活动报告 | Weekly Activity Report
    2026-12-14 – 2026-12-20

    🏆 累计打卡天数 | Most accumulated days
    1. Alice — 7/7 天 (days)
    2. Charlie — 6/7 天 (days)
    3. Bob — 5/7 天 (days)

    🔥 最长连续打卡 | Longest consecutive streak
    1. Alice — 7 天 (days)
    2. Bob — 5 天 (days)
    3. Charlie — 3 天 (days)

    打卡人数 | Completion participants: 3
    累计打卡天数 | Total completed days: 18

    🎙️ 本周累计语音练习时长 | Total voice practice time this week
    1. Alice — 4h 30m 00s
    2. Bob — 3h 10m 00s
    3. Charlie — 2h 45m 00s
    4. David — 0h 15m 00s

## Voice practice | 语音练习

After /setup, an administrator can select regular Discord voice channels one by one:

- `/track-voice channel:#Practice A`
- `/track-voice channel:#Practice B`
- `/remove-track-voice channel:#Practice A`
- `/voice-threshold minutes:30` (default; supports 1–1440 minutes per activity day).
- `/voice-channels` shows the current selection and threshold.

The channel parameter opens Discord's voice channel picker. The bot must be able to view each selected channel; it does not need to join, speak in, or record that channel.

A member who spends 10 minutes in Practice A, then 20 minutes in Practice B, reaches the default 30-minute daily threshold. The time is accumulated per server and user, across all selected channels, independently of manual /completed. Moving directly between two tracked channels counts the actual interval once, not twice. Rejoining later the same day continues the same total. Members can manually complete before or after reaching the threshold without receiving double credit.

- Auto-completion occurs at a voice event or checkpoint (every 15 seconds) after the threshold is reached; members do not need to leave the channel.
- Dates split exactly at 04:00 Toronto local time, even for sessions that span midnight, Monday or daylight-saving changes.
- /stats shows today's, weekly and lifetime voice durations plus the threshold.
- The third weekly ranking shows the total voice time during that activity week, including members below the auto-completion threshold. Ties are assigned using whole displayed seconds.
- /undo removes the current day's completion and prevents voice auto-completion from immediately re-awarding that day. Voice time remains; manually completing again is allowed.
- Lowering the threshold may automatically qualify existing voice time on the current activity day. Raising it does not revoke already recorded completions.
- Removing a tracked channel stops future counting in it and does not delete historical totals or other tracked channels.
- Humans present in a selected channel are counted regardless of mute/deafen status or whether they are actually playing an instrument. Bots are excluded. This measures **presence**, not proof of practice.
- No audio, voice contents, speech, recordings, messages, or microphone activity are collected. Only membership duration, display name, ID and per-day totals are stored. Tell members clearly which channels are tracked and that weekly time rankings are public within the report channel; provide an untracked alternative.
- The bot checkpoints every 15 seconds while connected. A clean shutdown flushes pending observed time. Unobserved offline time is not credited; a crash or disconnect can lose the time since the last checkpoint. On reconnection the bot starts fresh intervals for visible members still in the selected channels.

管理员可通过 /添加语音追踪 和 /移除语音追踪 选择多个语音练习频道。所有频道的时长会按用户、服务器及打卡日期累计到同一总时长。默认每日累计 30 分钟自动打卡，可用 /语音打卡时长 调整。/统计 显示每日、本周和历史累计时长，每周报告新增总语音时长排行榜。不录音、不监听语音内容，仅记录在指定频道中的停留时间。

### Scoring rules

- Every activity day begins at 04:00 local Toronto time, and ends just before the next 04:00. At 03:59 Monday a submission counts toward Sunday; at 04:00 it counts toward Monday.
- The weekly reporting period starts Monday 04:00 and ends the following Monday 04:00; the end is exclusive. The week is made of seven local calendar activity days, not a fixed number of elapsed seconds. Daylight saving changes are handled by the IANA timezone `America/Toronto`.
- Accumulated days = unique completed activity dates in that week, maximum seven.
- Weekly longest streak = longest run of consecutive completed dates **within** the week, maximum seven. For example, Mon/Tue/Wed/Fri/Sat/Sun gives six accumulated days and a three-day longest streak.
- Lifetime total = all distinct activity dates. Lifetime personal best and ongoing streak can span weeks. If today is not completed yet, yesterday's running streak remains active until today's activity day ends.
- Ties use competition ranking: 1, 1, 3. Names alphabetically order tied entries without breaking the tie. Users are identified by their Discord IDs, not names.
- Each weekly report displays the last recorded display name within the week. Different users with the same display name are still distinct.
- All slash-command responses are private (ephemeral). The weekly report is public in the configured channel and lists only members who recorded at least one day. An empty week produces an empty report.
- This is an honor-system check-in, not proof of activity.

## 1. Create your Discord application

1. Sign in to [Discord Developer Portal](https://discord.com/developers/applications).
2. Select **New Application**, name it e.g. Activity Recorder, and create it.
3. Open **Bot**, reset the token if necessary, and store the token securely. Do not share the token or upload it to GitHub.
4. In **Installation**, enable Guild Install (server installation) and set the scopes to `bot` and `applications.commands`. If using the OAuth2 URL Generator instead, select the same scopes there.
5. Grant only **View Channels** and **Send Messages** for a normal text channel. Do not grant Administrator to the bot.
6. Copy the installation URL, open it, and install the application on your server. You need permission to manage the server.
7. No privileged gateway intents are required. The non-privileged Voice States intent is enabled in bot.py. Leave Message Content, Server Members, and Presence intents off.

The official [Discord getting-started guide](https://docs.discord.com/developers/quick-start/getting-started) and [discord.py FAQ](https://discordpy.readthedocs.io/en/stable/faq.html) are useful if the portal labels change.

## 2. Choose a report channel

Create or choose a normal server text channel such as #weekly-activity. You do not need to enable Developer Mode or copy any IDs. Ensure the bot can view and send messages there.

After starting the bot, have a server administrator run `/setup` or `/初始化` in that chosen channel. The command automatically reads the server and current channel IDs from the interaction and saves them. Repeat in each server once. Commands are registered globally, so they may take some time to appear in newly installed servers; refresh Discord if needed.

To change the report channel, run /setup again in the new channel. Activity history, streaks and report delivery markers are preserved. The bot operates independently in each server. All other slash commands require setup first.

## 3. Prepare the files and run locally

Extract this ZIP. Open a terminal in the extracted `discord-activity-recorder` directory (the folder containing bot.py).

Use Python 3.11 or newer.

### Windows PowerShell

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    notepad .env

### Ubuntu / macOS

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    cp .env.example .env
    nano .env

Fill in your new private `.env` file:

    DISCORD_TOKEN=your_actual_bot_token
    DATA_DIR=data

Do not put real values into .env.example. The time zone and cutoff are intentionally fixed by the requirements in activity_recorder/scoring.py.

Start the bot:

Windows:

    .\.venv\Scripts\python.exe bot.py

Linux/macOS (with virtual environment active):

    python bot.py

Expected logs include "Synced 20 global commands" and "Connected as ...".

The registry database and data directory are created automatically; each server database is created during setup. Keep the terminal open and your computer powered on while testing. Stop the bot with Ctrl+C.

## 4. Test it in Discord

0. As a server administrator, run /setup in the desired report channel. Confirm the private setup confirmation.
1. Enter /completed. A private confirmation should appear.
2. Repeat /completed or use /打卡. The bot should indicate you already completed today; both commands share the same record.
3. Enter /stats. Your total should be one (for a new database), and the ongoing streak should be one.
4. Enter /leaderboard. Your current weekly total should be one.
5. Enter /undo. Check /stats, then complete again.
6. Ask another server member to submit, and verify the weekly leaderboard shares first place for equal scores.
7. From an administrator account enter /report. It previews the previously finished week (empty if no previous records exist). Verify a non-admin cannot use it.

8. Invite the same bot to a second server, run /setup there, and check that its /stats and /leaderboard do not include records from the first server.

The automated tests simulate Monday cutoff, DST and report tracking without waiting for Monday. No test sends messages or requires credentials.

## 5. Publish to GitHub

Create a new **private** empty repository on [GitHub](https://github.com/new) named discord-activity-recorder. Do not add a README, .gitignore or license on GitHub if initializing locally; those files (except a license) are already supplied.

In the project directory:

    git init -b main
    git add .
    git status --short

Confirm **.env, data/, .venv/ and any database files are absent** from the staged list. The provided .gitignore excludes them. Then:

    git commit -m "Initial weekly activity recorder"
    git remote add origin https://github.com/YOUR_USERNAME/discord-activity-recorder.git
    git push -u origin main

GitHub may request authentication. Use GitHub's normal browser login, GitHub CLI, Git Credential Manager or SSH, not your Discord token. No GitHub credentials belong in the project.

The hidden .github/workflows/tests.yml file runs tests automatically on pushes and pull requests, using Python 3.11–3.13. GitHub Actions is for CI testing, not continuously hosting the bot.

## 6. Host continuously

### Option A: Ubuntu computer or VPS (systemd)

Keep the project in a stable directory, e.g. /home/YOUR_USERNAME/discord-activity-recorder. Follow the local Linux setup first.

Restrict permissions on the credentials:

    chmod 600 .env

Create the service:

    sudo nano /etc/systemd/system/activity-recorder.service

Paste and replace YOUR_USERNAME and all project paths as needed:

    [Unit]
    Description=Discord weekly activity recorder
    After=network-online.target
    Wants=network-online.target

    [Service]
    Type=simple
    User=YOUR_USERNAME
    WorkingDirectory=/home/YOUR_USERNAME/discord-activity-recorder
    ExecStart=/home/YOUR_USERNAME/discord-activity-recorder/.venv/bin/python /home/YOUR_USERNAME/discord-activity-recorder/bot.py
    Restart=on-failure
    RestartSec=10

    [Install]
    WantedBy=multi-user.target

Start and inspect:

    sudo systemctl daemon-reload
    sudo systemctl enable --now activity-recorder
    sudo systemctl status activity-recorder
    journalctl -u activity-recorder -f

To deploy future changes: pull changes from GitHub, reinstall requirements inside the virtual environment, then run `sudo systemctl restart activity-recorder`.

### Option B: GitHub-connected cloud worker (e.g. Railway)

Use a provider that supports long-running background processes and persistent disks. Check its current plan, pricing, billing limits and interface before deploying.

1. Create a service from your GitHub repository.
2. Configure Python 3.11+ and install with `python -m pip install -r requirements.txt` if not detected automatically.
3. Set the start command to `python bot.py`.
4. Add DISCORD_TOKEN and DATA_DIR as private service environment variables.
5. Mount a persistent volume at /data and set DATA_DIR=/data.
6. Deploy and examine the worker logs. Enable auto-restart, use **one replica**, and avoid web-server-only/sleeping services. The bot uses an outbound Discord Gateway connection and does not need an HTTP port.

A persistent disk is mandatory to preserve activity and scheduling state on deploys. Free web tiers may be insufficient. Never run the same bot token/database on two instances concurrently.

## 7. Automated tests

    python -m unittest discover -s tests -v

The pure calendar, scoring, SQLite, and formatting tests use standard Python modules (Windows also needs tzdata). The Discord command registration test requires the dependencies in requirements.txt. No tests use a token. CI installs the dependencies before running all tests.

## 8. Database and operational notes

- The servers.db SQLite registry stores the configured server and report channel IDs. Each data/guilds/<guild_id>/activity.db stores only that server’s Discord IDs, display names, activity dates, UTC timestamps, first-setup baseline and delivered week markers.
- Only the stored name is displayed publicly; IDs are not printed in reports. Reports escape formatting and suppress Discord mentions.
- Do not commit the database to GitHub. Inform members of the public leaderboard and indefinite retention. Restrict file/backups to authorized maintainers. There is no self-service historical deletion command; /undo only affects the current day.
- To back up, stop the bot and copy the entire DATA_DIR (including all registry and guild databases and any SQLite sidecar files), or use SQLite's backup API for each database while running. Keep the backups private.
- The app automatically uses separate database files for each server. Use one running worker for all servers. When removed from a server, delivery is skipped; its database is retained until an operator deletes it.
- The scheduler checks every 15 seconds. Normal delivery is at 04:00 or within about 15 seconds, plus Discord/network delay. The database suppresses repeated successful reports on ordinary restarts. If offline, it sends the latest missed completed week when restarted; it does not replay multiple old weeks. First setup of each server does not post old reports.
- Discord delivery and SQLite writes cannot be made one atomic transaction. If the process stops after sending but before marking sent, or a multi-message send partially fails, retrying may repeat some or all messages. Failed sends are retried at the next 15-second check.
- No pre-existing database is imported automatically. See the upgrade instructions below if you used the earlier single-server version.
- Large reports are split across Discord messages. A duplicate display name can look ambiguous, but the scoring is separate by ID.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Bot offline | Is the worker running? Are credentials correct? Check logs. |
| Missing slash commands | Confirm the Guild Install scopes and permissions. Restart to sync; refresh Discord and allow global commands to propagate. |
| /report denied | It requires actual Administrator permission, not just bot-related permissions. |
| No weekly message | Check that /setup was run in the intended channel, channel permissions, logs, local cutoff and first-setup behaviour. |
| Data lost after redeploy | Verify that DATA_DIR points to a persistent, writable volume that contains the registry and guild databases. |
| Timezone not found | Install requirements.txt (includes tzdata). |
| Database belongs to another server | Verify the correct database is in the guild-specific folder; do not move data across servers. |
| Token exposed | Reset the token in Developer Portal and update private configuration immediately. Remove any exposed secrets from repository history. |

## Project structure

    bot.py                         Bilingual Discord commands, report presentation, and scheduler
    activity_recorder/scoring.py   Calendar dates, streaks, rankings
    activity_recorder/registry.py  Server setup and configuration
    activity_recorder/voice.py     Voice channel configuration, durations and automatic completions
    activity_recorder/storage.py   SQLite persistence and delivery markers
    activity_recorder/reporting.py Message formatting and pagination
    tests/                         Offline automated tests
    requirements.txt               Python runtime dependencies
    .env.example                   Empty configuration template
    .gitignore                     Protect secrets and database
    .github/workflows/tests.yml    GitHub Actions CI


## Upgrading from the single-server weekly recorder (optional)

If you never ran the previous version, skip this section. Otherwise:

1. Stop the old bot and back up its entire database directory. Do not run two copies of the same bot.
2. Deploy the multi-server project with the same token. Keep the old data safe. Set DATA_DIR to a new persistent directory if desired.
3. If you want to preserve the old weekly recorder's activity history, before starting the new bot copy the old activity.db (and any remaining SQLite sidecar files, with the old bot stopped) to DATA_DIR/guilds/OLD_GUILD_ID/activity.db. The old database must belong to that exact guild. The copied database retains history and report delivery markers; it is not imported automatically.
4. Add LEGACY_GUILD_ID=OLD_GUILD_ID to .env **only** for an old server where version 1 registered guild-specific commands. The next startup will clear that application's guild-specific commands in that server so the new global commands take precedence. Remove the variable after successful startup. Do not use this option if the application has other guild-specific commands you wish to keep.
5. Start the new bot, then run /setup in each server's intended text channel.
6. Verify /stats and /leaderboard in the old server, and check that the new server is independent.

The new version does not read GUILD_ID, REPORT_CHANNEL_ID, or DATABASE_PATH. The only required variable is DISCORD_TOKEN; DATA_DIR defaults to data.



## Upgrading from the bilingual multi-server version

Stop the previous bot. Back up the complete DATA_DIR, keep your existing .env and copy this project's updated source files (bot.py, activity_recorder/voice.py, README.md, tests/) into the old project or replace the application folder with this package while keeping the original configuration and data directory.

Voice configuration and total tables are created automatically in each existing per-server SQLite database at startup and for new servers at /setup. There is no destructive database migration, and no new environment variable or Discord bot token is required. Restart the bot; it will sync all 20 global commands. Existing server configuration, manual activity history, and report markers are preserved. Run /track-voice individually for each selected practice channel, and optionally change /voice-threshold. Until a server has selected a voice channel, it remains manual-only.

升级时停止旧机器人并备份 DATA_DIR；保留原有 .env 及数据目录。替换 bot.py、activity_recorder/voice.py、README.md 和 tests/，重启后会自动创建语音统计表并同步 20 条命令。已配置的服务器无需再次初始化，管理员只需添加要追踪的语音频道。
