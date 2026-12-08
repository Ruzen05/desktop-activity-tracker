"""Tests for session coalescing, idle cutoff, weekly reports, exports, and PNG charts."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from activity_tracker.config import Settings
from activity_tracker.db import Database
from activity_tracker.models import WindowSample
from activity_tracker.services.charts import (
    render_hourly_focus_chart,
    render_top_apps_chart,
    render_weekly_category_chart,
)
from activity_tracker.services.reports import (
    build_weekly_report,
    export_report_csv,
    export_report_markdown,
)
from activity_tracker.services.tracker import ActivityTracker, seed_demo_data

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


async def test_db_wal_and_migrations(tmp_path: Path) -> None:
    """Database initializes WAL mode, foreign keys, and records applied migrations."""
    db_file = tmp_path / "tracker.db"
    async with Database(db_file) as db:
        async with db.connection.execute("PRAGMA journal_mode;") as cur:
            mode = (await cur.fetchone())[0]
        assert str(mode).lower() == "wal"

        async with db.connection.execute("SELECT version FROM schema_migrations;") as cur:
            versions = [row[0] for row in await cur.fetchall()]
        assert "001_initial.sql" in versions


async def test_heartbeat_coalescing_and_idle_cutoff(tmp_path: Path) -> None:
    """Consecutive matching heartbeats coalesce; idle heartbeats are ignored."""
    db_file = tmp_path / "coalesce.db"
    settings = Settings(
        db_path=db_file,
        poll_interval_seconds=10,
        idle_threshold_seconds=300,
        coalesce_gap_seconds=60,
    )
    base_time = datetime(2026, 12, 8, 9, 0, 0, tzinfo=UTC)

    async with Database(db_file) as db:
        tracker = ActivityTracker(db, settings)

        # Beat 1 & Beat 2 (10s apart) -> coalesced into a single 20s session
        s1 = WindowSample("code.exe", "tracker.py", 101, 2.0, False, base_time)
        s2 = WindowSample(
            "code.exe", "tracker.py", 101, 4.0, False, base_time + timedelta(seconds=10)
        )
        res1 = await tracker.record_heartbeat(s1)
        res2 = await tracker.record_heartbeat(s2)
        assert res1 is not None and res2 is not None
        assert res1.id == res2.id
        assert res2.duration_seconds == 20

        # Idle beat -> skipped completely
        idle_sample = WindowSample(
            "code.exe", "tracker.py", 101, 320.0, True, base_time + timedelta(seconds=20)
        )
        idle_res = await tracker.record_heartbeat(idle_sample)
        assert idle_res is None

        # Beat 3 after >60s gap -> creates new session row
        s3 = WindowSample(
            "code.exe", "tracker.py", 101, 1.0, False, base_time + timedelta(seconds=100)
        )
        res3 = await tracker.record_heartbeat(s3)
        assert res3 is not None
        assert res3.id != res2.id
        assert res3.duration_seconds == 10

        # Beat 4 with different window title -> creates third session row
        s4 = WindowSample(
            "chrome.exe", "YouTube - Gaming", 202, 0.0, False, base_time + timedelta(seconds=110)
        )
        res4 = await tracker.record_heartbeat(s4)
        assert res4 is not None
        assert res4.category == "Entertainment"
        assert res4.is_productive is False

        sessions = await db.list_sessions()
        assert len(sessions) == 3


async def test_weekly_report_exports_and_png_charts(tmp_path: Path) -> None:
    """Weekly report computes accurate scores and renders Markdown, CSV, and valid PNG charts."""
    db_file = tmp_path / "reports.db"
    ref_day = date(2026, 12, 8)

    async with Database(db_file) as db:
        inserted = await seed_demo_data(db, days=7, reference_date=ref_day, reset=True)
        assert inserted > 0

        report = await build_weekly_report(db, days=7, reference_date=ref_day)
        assert report.total_active_seconds > 0
        assert report.productive_seconds > report.distraction_seconds
        expected_score = round((report.productive_seconds / report.total_active_seconds) * 100.0, 1)
        assert report.productivity_score == expected_score
        assert report.peak_focus_hour is not None
        assert len(report.daily_breakdown) == 7
        assert "Deep Work" in report.category_totals
        assert report.top_apps[0].total_seconds >= report.top_apps[-1].total_seconds

        md_text = export_report_markdown(report)
        assert "# Desktop Activity Report" in md_text
        assert "Productivity Score:" in md_text
        assert "Deep Work" in md_text

        csv_text = export_report_csv(report)
        rows = list(csv.reader(io.StringIO(csv_text)))
        assert rows[0][0] == "section"
        assert any(row[0] == "daily" for row in rows[1:])
        assert any(row[0] == "app" for row in rows[1:])

        cat_png = render_weekly_category_chart(report)
        apps_png = render_top_apps_chart(report)
        hourly_png = render_hourly_focus_chart(report)

        assert cat_png.startswith(PNG_MAGIC)
        assert apps_png.startswith(PNG_MAGIC)
        assert hourly_png.startswith(PNG_MAGIC)
        assert len(cat_png) > 1000
        assert len(apps_png) > 1000
        assert len(hourly_png) > 1000
