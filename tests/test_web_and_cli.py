"""Tests for the FastAPI dashboard/API and Typer CLI commands."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from activity_tracker.cli import app as cli_app
from activity_tracker.config import Settings
from activity_tracker.models import WindowSample
from activity_tracker.services import tracker as tracker_service
from activity_tracker.web import create_app

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
runner = CliRunner()


def test_web_api_and_dashboard(tmp_path: Path) -> None:
    """FastAPI endpoints serve health, dashboard HTML, weekly JSON, rules, and PNG charts."""
    db_file = tmp_path / "web.db"

    # Seed via CLI first so dashboard & API have data
    seed_result = runner.invoke(cli_app, ["seed-demo", "--days", "3", "--db", str(db_file)])
    assert seed_result.exit_code == 0

    web_app = create_app(Settings(db_path=db_file))
    with TestClient(web_app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "database": "ok"}

        home = client.get("/")
        assert home.status_code == 200
        assert "Desktop Activity Tracker" in home.text
        assert "/api/charts/categories.png" in home.text

        weekly = client.get("/api/weekly?days=3")
        assert weekly.status_code == 200
        weekly_data = weekly.json()
        assert weekly_data["days"] == 3
        assert weekly_data["total_active_seconds"] > 0

        apps = client.get("/api/apps?days=3&limit=5")
        assert apps.status_code == 200
        assert len(apps.json()["apps"]) <= 5

        created = client.post(
            "/api/rules",
            json={
                "app_pattern": "obsidian.exe",
                "category": "Knowledge Base",
                "is_productive": True,
            },
        )
        assert created.status_code == 201
        assert created.json()["app_pattern"] == "obsidian.exe"

        listed = client.get("/api/rules")
        assert listed.status_code == 200
        assert any(r["app_pattern"] == "obsidian.exe" for r in listed.json()["rules"])

        for kind in ("categories", "apps", "hourly"):
            chart_resp = client.get(f"/api/charts/{kind}.png?days=3")
            assert chart_resp.status_code == 200
            assert chart_resp.headers["content-type"] == "image/png"
            assert chart_resp.content.startswith(PNG_MAGIC)

        missing = client.get("/api/charts/unknown.png")
        assert missing.status_code == 404


def test_cli_commands_end_to_end(tmp_path: Path, monkeypatch) -> None:
    """Typer CLI commands handle rules, sample-once, seeding, reports, and chart generation."""
    db_file = tmp_path / "cli.db"
    md_out = tmp_path / "out" / "weekly.md"
    csv_out = tmp_path / "out" / "weekly.csv"
    charts_dir = tmp_path / "charts"

    help_res = runner.invoke(cli_app, ["--help"])
    assert help_res.exit_code == 0
    assert "watch" in help_res.stdout
    assert "seed-demo" in help_res.stdout

    # Rule add / list / remove
    add_res = runner.invoke(
        cli_app,
        ["rule", "add", "linear.exe", "Project Management", "--productive", "--db", str(db_file)],
    )
    assert add_res.exit_code == 0
    assert "linear.exe" in add_res.stdout

    list_res = runner.invoke(cli_app, ["rule", "list", "--db", str(db_file)])
    assert list_res.exit_code == 0
    assert "linear.exe" in list_res.stdout

    # Sample once with mocked collector
    monkeypatch.setattr(
        tracker_service,
        "collect_active_window",
        lambda **kwargs: WindowSample(
            app_name="linear.exe",
            window_title="Sprint Planning",
            pid=777,
            idle_seconds=0.0,
            is_idle=False,
            captured_at=datetime.now().astimezone(),
        ),
    )
    sample_res = runner.invoke(cli_app, ["sample-once", "--db", str(db_file)])
    assert sample_res.exit_code == 0
    assert "Project Management" in sample_res.stdout

    # Seed demo + report + charts
    seed_res = runner.invoke(cli_app, ["seed-demo", "--days", "5", "--db", str(db_file)])
    assert seed_res.exit_code == 0

    report_res = runner.invoke(
        cli_app,
        [
            "report",
            "--days",
            "5",
            "--out-md",
            str(md_out),
            "--out-csv",
            str(csv_out),
            "--db",
            str(db_file),
        ],
    )
    assert report_res.exit_code == 0
    assert md_out.exists() and "# Desktop Activity Report" in md_out.read_text(encoding="utf-8")
    assert csv_out.exists() and "daily" in csv_out.read_text(encoding="utf-8")

    charts_res = runner.invoke(
        cli_app,
        ["charts", "--days", "5", "--out-dir", str(charts_dir), "--db", str(db_file)],
    )
    assert charts_res.exit_code == 0
    for filename in ("weekly_categories.png", "top_apps.png", "hourly_focus.png"):
        png_path = charts_dir / filename
        assert png_path.exists()
        assert png_path.read_bytes().startswith(PNG_MAGIC)

    rm_res = runner.invoke(cli_app, ["rule", "remove", "linear.exe", "--db", str(db_file)])
    assert rm_res.exit_code == 0
