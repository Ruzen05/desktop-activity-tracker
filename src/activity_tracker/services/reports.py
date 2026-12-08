"""Productivity analytics, weekly roll-ups, and Markdown/CSV exporters."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from activity_tracker.db import Database
from activity_tracker.models import (
    ActivitySession,
    AppSummary,
    DailyBreakdown,
    HourlyFocus,
    WeeklyReport,
)


def format_duration(seconds: int) -> str:
    """Format a duration in seconds into a concise human-readable string."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def _attribute_hourly_seconds(
    session: ActivitySession,
    hourly_totals: list[int],
    hourly_productive: list[int],
) -> None:
    """Distribute a session's duration across the 24-hour clock."""
    duration = max(0, session.duration_seconds)
    if duration == 0:
        return

    start_dt = datetime.fromisoformat(session.started_at)
    end_dt = start_dt + timedelta(seconds=duration)
    cursor = start_dt

    while cursor < end_dt:
        next_hour = (cursor.replace(minute=0, second=0, microsecond=0)) + timedelta(hours=1)
        chunk_end = min(end_dt, next_hour)
        chunk_seconds = round((chunk_end - cursor).total_seconds())
        if chunk_seconds <= 0:
            break
        hour_idx = cursor.hour
        hourly_totals[hour_idx] += chunk_seconds
        if session.is_productive:
            hourly_productive[hour_idx] += chunk_seconds
        cursor = chunk_end


def compute_weekly_report(
    sessions: list[ActivitySession],
    *,
    days: int = 7,
    reference_date: date | None = None,
    daily_goal_minutes: int = 240,
) -> WeeklyReport:
    """Aggregate activity sessions into a structured multi-day productivity report."""
    window_days = max(1, days)
    end_day = reference_date or date.today()
    start_day = end_day - timedelta(days=window_days - 1)

    total_active = 0
    productive_total = 0
    category_counts: Counter[str] = Counter()
    app_seconds: Counter[str] = Counter()
    app_sessions: Counter[str] = Counter()
    app_categories: dict[str, Counter[str]] = defaultdict(Counter)
    app_prod_seconds: Counter[str] = Counter()

    daily_totals: Counter[str] = Counter()
    daily_productive: Counter[str] = Counter()
    hourly_totals = [0] * 24
    hourly_productive = [0] * 24

    for session in sessions:
        dur = max(0, session.duration_seconds)
        total_active += dur
        if session.is_productive:
            productive_total += dur
            daily_productive[session.session_date] += dur
            app_prod_seconds[session.app_name] += dur

        category_counts[session.category] += dur
        app_seconds[session.app_name] += dur
        app_sessions[session.app_name] += 1
        app_categories[session.app_name][session.category] += dur
        daily_totals[session.session_date] += dur
        _attribute_hourly_seconds(session, hourly_totals, hourly_productive)

    distraction_total = max(0, total_active - productive_total)
    productivity_score = (
        round((productive_total / total_active) * 100.0, 1) if total_active > 0 else 0.0
    )

    sorted_categories = dict(sorted(category_counts.items(), key=lambda item: (-item[1], item[0])))

    top_apps: list[AppSummary] = []
    for app_name, secs in sorted(app_seconds.items(), key=lambda item: (-item[1], item[0])):
        primary_cat = app_categories[app_name].most_common(1)[0][0]
        is_prod = app_prod_seconds[app_name] >= (secs / 2.0)
        share = round((secs / total_active) * 100.0, 1) if total_active > 0 else 0.0
        top_apps.append(
            AppSummary(
                app_name=app_name,
                category=primary_cat,
                is_productive=is_prod,
                total_seconds=secs,
                session_count=app_sessions[app_name],
                share_percent=share,
            )
        )

    daily_breakdown: list[DailyBreakdown] = []
    for offset in range(window_days):
        day_iso = (start_day + timedelta(days=offset)).isoformat()
        d_total = daily_totals[day_iso]
        d_prod = daily_productive[day_iso]
        d_dist = max(0, d_total - d_prod)
        d_score = round((d_prod / d_total) * 100.0, 1) if d_total > 0 else 0.0
        daily_breakdown.append(
            DailyBreakdown(
                session_date=day_iso,
                total_seconds=d_total,
                productive_seconds=d_prod,
                distraction_seconds=d_dist,
                productivity_score=d_score,
            )
        )

    hourly_focus = [
        HourlyFocus(
            hour=hour,
            total_seconds=hourly_totals[hour],
            productive_seconds=hourly_productive[hour],
        )
        for hour in range(24)
    ]

    peak_focus_hour: int | None = None
    best_prod_hour_secs = max(hourly_productive)
    if best_prod_hour_secs > 0:
        peak_focus_hour = hourly_productive.index(best_prod_hour_secs)

    return WeeklyReport(
        start_date=start_day.isoformat(),
        end_date=end_day.isoformat(),
        days=window_days,
        total_active_seconds=total_active,
        productive_seconds=productive_total,
        distraction_seconds=distraction_total,
        productivity_score=productivity_score,
        daily_goal_minutes=daily_goal_minutes,
        peak_focus_hour=peak_focus_hour,
        category_totals=sorted_categories,
        top_apps=top_apps,
        daily_breakdown=daily_breakdown,
        hourly_focus=hourly_focus,
    )


async def build_weekly_report(
    db: Database,
    *,
    days: int = 7,
    reference_date: date | None = None,
    default_goal_minutes: int = 240,
) -> WeeklyReport:
    """Query SQLite sessions and build a weekly productivity report."""
    window_days = max(1, days)
    end_day = reference_date or date.today()
    start_day = end_day - timedelta(days=window_days - 1)

    sessions = await db.list_sessions(
        start_date=start_day.isoformat(),
        end_date=end_day.isoformat(),
    )
    goal = await db.get_daily_goal(end_day.isoformat())
    goal_minutes = goal.target_productive_minutes if goal is not None else default_goal_minutes

    return compute_weekly_report(
        sessions,
        days=window_days,
        reference_date=end_day,
        daily_goal_minutes=goal_minutes,
    )


def export_report_markdown(report: WeeklyReport) -> str:
    """Render a WeeklyReport as a structured Markdown document."""
    peak_label = (
        f"{report.peak_focus_hour:02d}:00 - {report.peak_focus_hour:02d}:59"
        if report.peak_focus_hour is not None
        else "N/A"
    )
    lines = [
        f"# Desktop Activity Report ({report.start_date} to {report.end_date})",
        "",
        "## Executive Summary",
        "",
        f"- **Window:** Last {report.days} day(s)",
        (
            f"- **Total Active Time:** {format_duration(report.total_active_seconds)} "
            f"({report.total_active_seconds}s)"
        ),
        (
            f"- **Productive Time:** {format_duration(report.productive_seconds)} "
            f"({report.productive_seconds}s)"
        ),
        f"- **Distraction / Non-Productive Time:** {format_duration(report.distraction_seconds)}",
        f"- **Productivity Score:** {report.productivity_score:.1f}%",
        f"- **Peak Focus Hour:** {peak_label}",
        f"- **Daily Productive Goal:** {report.daily_goal_minutes} min",
        "",
        "## Category Breakdown",
        "",
        "| Category | Duration | Share |",
        "| --- | --- | --- |",
    ]

    if report.category_totals:
        for category, secs in report.category_totals.items():
            share = (
                (secs / report.total_active_seconds * 100.0) if report.total_active_seconds else 0.0
            )
            lines.append(f"| {category} | {format_duration(secs)} | {share:.1f}% |")
    else:
        lines.append("| _No activity recorded_ | 0s | 0.0% |")

    lines.extend(
        [
            "",
            "## Top Applications",
            "",
            "| Application | Category | Productive | Sessions | Duration | Share |",
            "| --- | --- | --- | ---: | --- | ---: |",
        ]
    )

    if report.top_apps:
        for app in report.top_apps[:15]:
            prod_badge = "Yes" if app.is_productive else "No"
            lines.append(
                f"| `{app.app_name}` | {app.category} | {prod_badge} | "
                f"{app.session_count} | {format_duration(app.total_seconds)} | "
                f"{app.share_percent:.1f}% |"
            )
    else:
        lines.append("| _No applications recorded_ | - | - | 0 | 0s | 0.0% |")

    lines.extend(
        [
            "",
            "## Daily Breakdown",
            "",
            "| Date | Total Active | Productive | Non-Productive | Score |",
            "| --- | --- | --- | --- | ---: |",
        ]
    )

    for day in report.daily_breakdown:
        lines.append(
            f"| {day.session_date} | {format_duration(day.total_seconds)} | "
            f"{format_duration(day.productive_seconds)} | "
            f"{format_duration(day.distraction_seconds)} | {day.productivity_score:.1f}% |"
        )

    lines.append("")
    return "\n".join(lines)


def export_report_csv(report: WeeklyReport) -> str:
    """Render daily breakdown and top apps from a WeeklyReport as uniform CSV rows."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "section",
            "key",
            "category",
            "is_productive",
            "total_seconds",
            "productive_seconds",
            "session_count",
            "percent",
        ]
    )

    for day in report.daily_breakdown:
        writer.writerow(
            [
                "daily",
                day.session_date,
                "All",
                "",
                day.total_seconds,
                day.productive_seconds,
                "",
                f"{day.productivity_score:.1f}",
            ]
        )

    for category, secs in report.category_totals.items():
        pct = (secs / report.total_active_seconds * 100.0) if report.total_active_seconds else 0.0
        writer.writerow(
            [
                "category",
                category,
                category,
                "",
                secs,
                "",
                "",
                f"{pct:.1f}",
            ]
        )

    for app in report.top_apps:
        writer.writerow(
            [
                "app",
                app.app_name,
                app.category,
                "true" if app.is_productive else "false",
                app.total_seconds,
                "",
                app.session_count,
                f"{app.share_percent:.1f}",
            ]
        )

    return buffer.getvalue()
