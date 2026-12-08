"""Typer + Rich command-line interface for Desktop Activity Tracker."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from activity_tracker.config import Settings, get_settings
from activity_tracker.db import Database
from activity_tracker.models import ActivitySession, WindowSample
from activity_tracker.services.charts import (
    render_hourly_focus_chart,
    render_top_apps_chart,
    render_weekly_category_chart,
)
from activity_tracker.services.reports import (
    build_weekly_report,
    export_report_csv,
    export_report_markdown,
    format_duration,
)
from activity_tracker.services.tracker import ActivityTracker, seed_demo_data
from activity_tracker.web import create_app

app = typer.Typer(
    name="activity-tracker",
    help="Cross-platform desktop activity tracker, categorizer, analytics & dashboard.",
    no_args_is_help=True,
)
rule_app = typer.Typer(
    name="rule",
    help="Manage custom application categorization rules.",
    no_args_is_help=True,
)
app.add_typer(rule_app, name="rule")

console = Console()


def _resolve_settings(db_path: Path | None) -> Settings:
    """Resolve configuration settings with optional CLI database override."""
    return get_settings(db_path_override=db_path)


def _format_sample_line(sample: WindowSample, session: ActivitySession | None) -> str:
    """Format a compact status line for sampled foreground window heartbeats."""
    ts = sample.captured_at.strftime("%H:%M:%S")
    if session is None:
        return (
            f"[dim]{ts}[/dim] [yellow]IDLE[/yellow] ({sample.idle_seconds:.0f}s) "
            f"- skipped recording ({sample.app_name})"
        )
    status_tag = (
        "[green]Productive[/green]" if session.is_productive else "[red]Non-Productive[/red]"
    )
    return (
        f"[dim]{ts}[/dim] [cyan]{session.app_name}[/cyan] | "
        f"[bold]{session.category}[/bold] ({status_tag}) | "
        f"session={format_duration(session.duration_seconds)} | "
        f"{session.window_title or '[no title]'}"
    )


@app.command("sample-once")
def sample_once(
    redact_titles: bool = typer.Option(
        False,
        "--redact-titles",
        help="Mask captured window titles as [REDACTED].",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Capture a single foreground window sample and record it if active."""
    settings = _resolve_settings(db_path)

    async def _run() -> tuple[WindowSample, ActivitySession | None]:
        async with Database(settings.db_path) as db:
            tracker = ActivityTracker(db, settings)
            return await tracker.sample_once(
                redact_titles=redact_titles or settings.privacy_redact_titles
            )

    sample, session = asyncio.run(_run())
    console.print(_format_sample_line(sample, session))


@app.command("watch")
def watch(
    interval: int = typer.Option(
        10,
        "--interval",
        min=1,
        help="Polling interval in seconds.",
    ),
    count: int | None = typer.Option(
        None,
        "--count",
        min=1,
        help="Optional number of samples to collect before exiting.",
    ),
    redact_titles: bool = typer.Option(
        False,
        "--redact-titles",
        help="Mask captured window titles as [REDACTED].",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Continuously monitor the active window and coalesce heartbeats into SQLite."""
    settings = _resolve_settings(db_path)
    console.print(
        Panel.fit(
            f"Watching active window every [bold cyan]{interval}s[/bold cyan]\n"
            f"Database: [dim]{settings.db_path}[/dim] | "
            f"Idle cutoff: {settings.idle_threshold_seconds}s",
            title="Desktop Activity Tracker",
        )
    )

    async def _run() -> None:
        async with Database(settings.db_path) as db:
            tracker = ActivityTracker(db, settings)
            await tracker.watch(
                interval_seconds=interval,
                max_iterations=count,
                redact_titles=redact_titles or settings.privacy_redact_titles,
                on_sample=lambda s, sess: console.print(_format_sample_line(s, sess)),
            )

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped watching.[/yellow]")


@app.command("seed-demo")
def seed_demo(
    days: int = typer.Option(7, "--days", min=1, max=90, help="Number of days to seed."),
    reset: bool = typer.Option(
        False,
        "--reset",
        help="Clear existing activity sessions before seeding demo data.",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Seed realistic multi-day activity sessions for reports and dashboard previews."""
    settings = _resolve_settings(db_path)

    async def _run() -> int:
        async with Database(settings.db_path) as db:
            return await seed_demo_data(db, days=days, reset=reset)

    inserted = asyncio.run(_run())
    console.print(
        f"[green]Seeded {inserted} demo activity sessions[/green] across {days} day(s) "
        f"into [cyan]{settings.db_path}[/cyan]."
    )


@app.command("report")
def report(
    days: int = typer.Option(7, "--days", min=1, max=90, help="Lookback window in days."),
    out_md: Path | None = typer.Option(
        None,
        "--out-md",
        help="Write weekly summary report as Markdown to this path.",
    ),
    out_csv: Path | None = typer.Option(
        None,
        "--out-csv",
        help="Write weekly breakdown as CSV to this path.",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Display productivity summary tables and optionally export Markdown/CSV."""
    settings = _resolve_settings(db_path)

    async def _run() -> object:
        async with Database(settings.db_path) as db:
            return await build_weekly_report(
                db,
                days=days,
                default_goal_minutes=settings.daily_goal_minutes,
            )

    weekly = asyncio.run(_run())
    peak_txt = (
        f"{weekly.peak_focus_hour:02d}:00 - {weekly.peak_focus_hour:02d}:59"
        if weekly.peak_focus_hour is not None
        else "N/A"
    )

    console.print(
        Panel.fit(
            f"[bold]Period:[/bold] {weekly.start_date} to {weekly.end_date} ({weekly.days}d)\n"
            f"[bold]Total Active:[/bold] {format_duration(weekly.total_active_seconds)}  |  "
            f"[bold green]Productive:[/bold green] "
            f"{format_duration(weekly.productive_seconds)}  |  "
            f"[bold cyan]Score:[/bold cyan] {weekly.productivity_score:.1f}%\n"
            f"[bold]Peak Focus Hour:[/bold] {peak_txt}  |  "
            f"[bold]Daily Goal:[/bold] {weekly.daily_goal_minutes}m",
            title="Productivity Report",
        )
    )

    apps_table = Table(title="Top Applications", show_header=True, header_style="bold cyan")
    apps_table.add_column("App")
    apps_table.add_column("Category")
    apps_table.add_column("Productive")
    apps_table.add_column("Sessions", justify="right")
    apps_table.add_column("Time", justify="right")
    apps_table.add_column("Share", justify="right")

    for item in weekly.top_apps[:12]:
        apps_table.add_row(
            item.app_name,
            item.category,
            "[green]Yes[/green]" if item.is_productive else "[red]No[/red]",
            str(item.session_count),
            format_duration(item.total_seconds),
            f"{item.share_percent:.1f}%",
        )
    console.print(apps_table)

    if out_md is not None:
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(export_report_markdown(weekly), encoding="utf-8")
        console.print(f"[green]Markdown report saved:[/green] {out_md}")

    if out_csv is not None:
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        out_csv.write_text(export_report_csv(weekly), encoding="utf-8")
        console.print(f"[green]CSV report saved:[/green] {out_csv}")


@app.command("charts")
def charts(
    days: int = typer.Option(7, "--days", min=1, max=90, help="Lookback window in days."),
    out_dir: Path = typer.Option(
        Path("charts_out"),
        "--out-dir",
        help="Directory where dark-mode PNG charts will be saved.",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Render dark-mode weekly category, top apps, and hourly focus PNG charts."""
    settings = _resolve_settings(db_path)

    async def _run() -> object:
        async with Database(settings.db_path) as db:
            return await build_weekly_report(
                db,
                days=days,
                default_goal_minutes=settings.daily_goal_minutes,
            )

    weekly = asyncio.run(_run())
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs = {
        out_dir / "weekly_categories.png": render_weekly_category_chart(weekly),
        out_dir / "top_apps.png": render_top_apps_chart(weekly),
        out_dir / "hourly_focus.png": render_hourly_focus_chart(weekly),
    }
    for file_path, png_bytes in outputs.items():
        file_path.write_bytes(png_bytes)
        console.print(f"[green]Saved chart:[/green] {file_path} ({len(png_bytes):,} bytes)")


@rule_app.command("add")
def rule_add(
    pattern: str = typer.Argument(
        ..., help="Application name or wildcard pattern (e.g. notion.exe)."
    ),
    category: str = typer.Argument(..., help="Target category label (e.g. Deep Work)."),
    productive: bool = typer.Option(
        True,
        "--productive/--distraction",
        help="Classify matching apps as productive or distraction.",
    ),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Add or update a custom application categorization rule."""
    settings = _resolve_settings(db_path)

    async def _run() -> object:
        async with Database(settings.db_path) as db:
            return await db.upsert_rule(pattern, category, productive)

    saved = asyncio.run(_run())
    flag = "[green]productive[/green]" if saved.is_productive else "[red]distraction[/red]"
    console.print(
        f"Saved rule: [cyan]{saved.app_pattern}[/cyan] -> [bold]{saved.category}[/bold] ({flag})"
    )


@rule_app.command("list")
def rule_list(
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """List all custom categorization rules stored in SQLite."""
    settings = _resolve_settings(db_path)

    async def _run() -> list[object]:
        async with Database(settings.db_path) as db:
            return await db.list_rules()

    rules = asyncio.run(_run())
    table = Table(title="Custom App Rules", show_header=True, header_style="bold cyan")
    table.add_column("Pattern")
    table.add_column("Category")
    table.add_column("Type")
    for rule in rules:
        table.add_row(
            rule.app_pattern,
            rule.category,
            "[green]Productive[/green]" if rule.is_productive else "[red]Distraction[/red]",
        )
    console.print(table)


@rule_app.command("remove")
def rule_remove(
    pattern: str = typer.Argument(..., help="Pattern to delete."),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Remove a custom categorization rule by pattern."""
    settings = _resolve_settings(db_path)

    async def _run() -> bool:
        async with Database(settings.db_path) as db:
            return await db.delete_rule(pattern)

    deleted = asyncio.run(_run())
    if deleted:
        console.print(f"[green]Removed rule:[/green] {pattern}")
    else:
        console.print(f"[yellow]No rule found for pattern:[/yellow] {pattern}")
        raise typer.Exit(code=1)


@app.command("serve")
def serve(
    host: str | None = typer.Option(None, "--host", help="Bind host for the FastAPI dashboard."),
    port: int | None = typer.Option(None, "--port", help="Bind port for the FastAPI dashboard."),
    db_path: Path | None = typer.Option(
        None,
        "--db",
        help="Override SQLite database file path.",
    ),
) -> None:
    """Launch the dark-mode FastAPI productivity dashboard and REST API."""
    settings = _resolve_settings(db_path)
    bind_host = host or settings.web_host
    bind_port = port or settings.web_port
    web_app = create_app(settings)
    console.print(
        f"Starting dashboard on [bold cyan]http://{bind_host}:{bind_port}[/bold cyan] "
        f"(DB: {settings.db_path})"
    )
    uvicorn.run(web_app, host=bind_host, port=bind_port)
