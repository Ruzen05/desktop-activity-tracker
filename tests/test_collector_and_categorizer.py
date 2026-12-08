"""Tests for cross-platform window collector, idle detection, and categorizer."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from activity_tracker.models import AppRule
from activity_tracker.services import collector
from activity_tracker.services.categorizer import categorize_activity


def test_collect_active_window_macos_and_idle(monkeypatch) -> None:
    """macOS probe parses osascript output and ioreg idle nanoseconds."""

    def fake_run(cmd, **kwargs):
        assert kwargs.get("shell") is False
        if cmd[0] == "osascript":
            return SimpleNamespace(returncode=0, stdout="Code\n4321\nmain.py - desktop-tracker\n")
        if cmd[0] == "ioreg":
            return SimpleNamespace(returncode=0, stdout='    "HIDIdleTime" = 45000000000\n')
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(collector.subprocess, "run", fake_run)

    sample = collector.collect_active_window(
        idle_threshold_seconds=300,
        redact_titles=False,
        captured_at=datetime(2026, 12, 8, 10, 0, tzinfo=UTC),
        platform="darwin",
    )

    assert sample.app_name == "Code"
    assert sample.pid == 4321
    assert sample.window_title == "main.py - desktop-tracker"
    assert sample.idle_seconds == 45.0
    assert sample.is_idle is False


def test_collect_active_window_linux_and_privacy_redaction(monkeypatch) -> None:
    """Linux probe extracts title/pid and redacts window title when configured."""

    def fake_run(cmd, **kwargs):
        assert kwargs.get("shell") is False
        if cmd[:2] == ["xdotool", "getactivewindow"]:
            return SimpleNamespace(returncode=0, stdout="998877\n")
        if cmd[:2] == ["xdotool", "getwindowname"]:
            return SimpleNamespace(returncode=0, stdout="Confidential Roadmap - Firefox\n")
        if cmd[:2] == ["xdotool", "getwindowpid"]:
            return SimpleNamespace(returncode=0, stdout="5512\n")
        if cmd[0] == "xprintidle":
            return SimpleNamespace(returncode=0, stdout="360000\n")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(collector.subprocess, "run", fake_run)
    monkeypatch.setattr(
        collector, "_get_process_name", lambda pid: "firefox" if pid == 5512 else "unknown"
    )

    sample = collector.collect_active_window(
        idle_threshold_seconds=300,
        redact_titles=True,
        captured_at=datetime(2026, 12, 8, 11, 0, tzinfo=UTC),
        platform="linux",
    )

    assert sample.app_name == "firefox"
    assert sample.pid == 5512
    assert sample.window_title == "[REDACTED]"
    assert sample.idle_seconds == 360.0
    assert sample.is_idle is True


def test_collect_active_window_windows_probe_and_fallback(monkeypatch) -> None:
    """Windows probe uses mocked probe helper and falls back to psutil when unavailable."""
    monkeypatch.setattr(collector, "_probe_windows", lambda: ("code.exe", "tracker.py", 1200))
    monkeypatch.setattr(collector, "_get_idle_seconds_windows", lambda: 12.5)

    sample = collector.collect_active_window(
        idle_threshold_seconds=300,
        redact_titles=False,
        platform="win32",
    )
    assert sample.app_name == "code.exe"
    assert sample.window_title == "tracker.py"
    assert sample.pid == 1200
    assert sample.idle_seconds == 12.5
    assert sample.is_idle is False

    # Fallback when OS probe returns None
    monkeypatch.setattr(collector, "_probe_windows", lambda: None)
    monkeypatch.setattr(
        collector,
        "_probe_psutil_fallback",
        lambda: ("python.exe", "Process fallback (python.exe)", 99),
    )
    fallback_sample = collector.collect_active_window(platform="win32")
    assert fallback_sample.app_name == "python.exe"
    assert fallback_sample.pid == 99


def test_categorizer_builtin_and_browser_title_cues() -> None:
    """Built-in rules classify IDEs, comms, media, and browser title cues accurately."""
    assert categorize_activity("code.exe", "app.py").category == "Deep Work"
    assert categorize_activity("pycharm64.exe", "project").is_productive is True
    assert categorize_activity("alacritty", "zsh").category == "Deep Work"

    slack_res = categorize_activity("slack.exe", "#backend")
    assert slack_res.category == "Communication"
    assert slack_res.is_productive is True

    discord_res = categorize_activity("discord.exe", "Gaming Chat")
    assert discord_res.category == "Communication"
    assert discord_res.is_productive is False

    media_res = categorize_activity("spotify.exe", "Focus Beats")
    assert media_res.category == "Media"
    assert media_res.is_productive is False

    research_res = categorize_activity("chrome.exe", "FastAPI Documentation - Google Chrome")
    assert research_res.category == "Research"
    assert research_res.is_productive is True

    ent_res = categorize_activity("firefox", "YouTube - Music Video")
    assert ent_res.category == "Entertainment"
    assert ent_res.is_productive is False


def test_categorizer_custom_rule_override() -> None:
    """User-defined app_rules override built-in classification."""
    rules = [
        AppRule(
            app_pattern="discord.exe",
            category="Team Comms",
            is_productive=True,
            created_at="2026-12-08T00:00:00+00:00",
        ),
        AppRule(
            app_pattern="*notion*",
            category="Planning",
            is_productive=True,
            created_at="2026-12-08T00:00:00+00:00",
        ),
    ]

    overridden = categorize_activity("discord.exe", "Standup Voice", custom_rules=rules)
    assert overridden.category == "Team Comms"
    assert overridden.is_productive is True
    assert overridden.matched_rule == "discord.exe"

    wildcard = categorize_activity("Notion.exe", "Q4 Roadmap", custom_rules=rules)
    assert wildcard.category == "Planning"
    assert wildcard.is_productive is True
