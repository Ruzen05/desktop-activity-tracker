"""Activity tracking service with heartbeat session coalescing and demo seeding."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date, datetime, timedelta

from activity_tracker.config import Settings
from activity_tracker.db import Database
from activity_tracker.models import ActivitySession, WindowSample
from activity_tracker.services.categorizer import categorize_activity
from activity_tracker.services.collector import collect_active_window


class ActivityTracker:
    """Coordinates window sampling, categorization, and heartbeat session coalescing."""

    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def record_heartbeat(
        self,
        sample: WindowSample,
        *,
        step_seconds: int | None = None,
    ) -> ActivitySession | None:
        """Persist or coalesce a sampled window heartbeat, skipping idle periods."""
        if sample.is_idle:
            return None

        increment = (
            step_seconds if step_seconds is not None else self.settings.poll_interval_seconds
        )
        increment = max(1, int(increment))

        rules = await self.db.list_rules()
        cat = categorize_activity(sample.app_name, sample.window_title, custom_rules=rules)

        session_date = sample.captured_at.date().isoformat()
        captured_iso = sample.captured_at.isoformat()
        latest = await self.db.get_latest_session(session_date)

        if (
            latest is not None
            and latest.app_name == sample.app_name
            and latest.window_title == sample.window_title
            and latest.category == cat.category
            and latest.is_productive == cat.is_productive
        ):
            latest_started = datetime.fromisoformat(latest.started_at)
            latest_ended = datetime.fromisoformat(latest.ended_at)
            gap_seconds = (sample.captured_at - latest_ended).total_seconds()
            if 0 <= gap_seconds <= float(self.settings.coalesce_gap_seconds):
                elapsed_from_start = round((sample.captured_at - latest_started).total_seconds())
                new_duration = max(latest.duration_seconds, elapsed_from_start + increment)
                return await self.db.extend_session(
                    session_id=latest.id,
                    ended_at=captured_iso,
                    duration_seconds=new_duration,
                )

        return await self.db.insert_session(
            app_name=sample.app_name,
            window_title=sample.window_title,
            category=cat.category,
            is_productive=cat.is_productive,
            started_at=captured_iso,
            ended_at=captured_iso,
            duration_seconds=increment,
            session_date=session_date,
        )

    async def sample_once(
        self, *, redact_titles: bool | None = None
    ) -> tuple[WindowSample, ActivitySession | None]:
        """Capture a single active window sample and record it if active."""
        redact = self.settings.privacy_redact_titles if redact_titles is None else redact_titles
        sample = collect_active_window(
            idle_threshold_seconds=self.settings.idle_threshold_seconds,
            redact_titles=redact,
        )
        session = await self.record_heartbeat(sample)
        return sample, session

    async def watch(
        self,
        *,
        interval_seconds: int | None = None,
        max_iterations: int | None = None,
        redact_titles: bool | None = None,
        on_sample: Callable[[WindowSample, ActivitySession | None], None] | None = None,
    ) -> int:
        """Continuously sample active windows at the configured polling interval."""
        interval = max(1, interval_seconds or self.settings.poll_interval_seconds)
        iterations = 0

        while max_iterations is None or iterations < max_iterations:
            sample, session = await self.sample_once(redact_titles=redact_titles)
            if on_sample is not None:
                on_sample(sample, session)
            iterations += 1
            if max_iterations is not None and iterations >= max_iterations:
                break
            await asyncio.sleep(interval)

        return iterations


async def seed_demo_data(
    db: Database,
    *,
    days: int = 7,
    reference_date: date | None = None,
    reset: bool = False,
) -> int:
    """Populate realistic multi-day demo sessions for reports, charts, and dashboard previews."""
    if reset:
        await db.clear_sessions()

    end_day = reference_date or date.today()
    tz = datetime.now().astimezone().tzinfo
    inserted = 0

    # Template blocks: (hour, minute, base_mins, app_name, title, category, productive)
    schedule_template: list[tuple[int, int, int, str, str, str, bool]] = [
        (9, 0, 85, "code.exe", "desktop-activity-tracker - Visual Studio Code", "Deep Work", True),
        (
            10,
            30,
            35,
            "chrome.exe",
            "FastAPI Lifespan & Async SQLite Docs - Google Chrome",
            "Research",
            True,
        ),
        (11, 10, 25, "slack.exe", "#eng-backend - Slack", "Communication", True),
        (11, 40, 65, "pycharm64.exe", "activity_tracker/services/tracker.py", "Deep Work", True),
        (13, 15, 25, "chrome.exe", "YouTube - Lo-Fi Beats & Tech Reviews", "Entertainment", False),
        (13, 45, 70, "WindowsTerminal.exe", "pwsh - pytest & ruff verification", "Deep Work", True),
        (15, 0, 30, "chrome.exe", "GitHub Pull Requests & Issues", "Research", True),
        (15, 35, 20, "spotify.exe", "Spotify - Focus Playlist", "Media", False),
        (16, 0, 55, "code.exe", "reports.py - Visual Studio Code", "Deep Work", True),
        (17, 0, 20, "teams.exe", "Daily Sync - Microsoft Teams", "Communication", True),
        (19, 30, 30, "discord.exe", "Discord - Community Lounge", "Communication", False),
    ]

    for offset in range(days - 1, -1, -1):
        day = end_day - timedelta(days=offset)
        day_iso = day.isoformat()
        # Vary daily durations deterministically so weekly charts show organic day-to-day curves.
        scale = 0.8 + ((days - offset) % 4) * 0.12
        for hour, minute, base_mins, app_name, title, category, is_prod in schedule_template:
            # Skip late evening or some entertainment on alternating days for realism
            if offset % 2 == 1 and app_name == "discord.exe":
                continue
            duration_sec = max(60, round(base_mins * scale * 60))
            start_dt = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
            end_dt = start_dt + timedelta(seconds=duration_sec)
            await db.insert_session(
                app_name=app_name,
                window_title=title,
                category=category,
                is_productive=is_prod,
                started_at=start_dt.isoformat(),
                ended_at=end_dt.isoformat(),
                duration_seconds=duration_sec,
                session_date=day_iso,
            )
            inserted += 1

        await db.upsert_daily_goal(day_iso, 240)

    return inserted
