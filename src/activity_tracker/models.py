"""Domain models for desktop activity collection, categorization, and reporting."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class WindowSample:
    """Single point-in-time foreground window and idle probe sample."""

    app_name: str
    window_title: str
    pid: int | None
    idle_seconds: float
    is_idle: bool
    captured_at: datetime


@dataclass(frozen=True, slots=True)
class CategoryResult:
    """Result of categorizing an application and window title."""

    category: str
    is_productive: bool
    matched_rule: str | None = None


@dataclass(frozen=True, slots=True)
class AppRule:
    """User-defined application categorization rule stored in SQLite."""

    app_pattern: str
    category: str
    is_productive: bool
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize rule to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ActivitySession:
    """Coalesced continuous desktop activity interval persisted in SQLite."""

    id: int
    app_name: str
    window_title: str
    category: str
    is_productive: bool
    started_at: str
    ended_at: str
    duration_seconds: int
    session_date: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize session to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DailyGoal:
    """Target productive minutes configured for a calendar date."""

    goal_date: str
    target_productive_minutes: int
    updated_at: str


@dataclass(frozen=True, slots=True)
class AppSummary:
    """Aggregated usage summary for a single application."""

    app_name: str
    category: str
    is_productive: bool
    total_seconds: int
    session_count: int
    share_percent: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize app summary to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DailyBreakdown:
    """Daily roll-up of active, productive, and distraction time."""

    session_date: str
    total_seconds: int
    productive_seconds: int
    distraction_seconds: int
    productivity_score: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize daily breakdown to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class HourlyFocus:
    """Hourly focus bucket across the 24-hour clock."""

    hour: int
    total_seconds: int
    productive_seconds: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize hourly focus bucket to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class WeeklyReport:
    """Complete multi-day productivity report for CLI, exports, charts, and web UI."""

    start_date: str
    end_date: str
    days: int
    total_active_seconds: int
    productive_seconds: int
    distraction_seconds: int
    productivity_score: float
    daily_goal_minutes: int
    peak_focus_hour: int | None
    category_totals: dict[str, int]
    top_apps: list[AppSummary]
    daily_breakdown: list[DailyBreakdown]
    hourly_focus: list[HourlyFocus]

    def to_dict(self) -> dict[str, Any]:
        """Serialize full report to a JSON-compatible dictionary."""
        return {
            "start_date": self.start_date,
            "end_date": self.end_date,
            "days": self.days,
            "total_active_seconds": self.total_active_seconds,
            "productive_seconds": self.productive_seconds,
            "distraction_seconds": self.distraction_seconds,
            "productivity_score": self.productivity_score,
            "daily_goal_minutes": self.daily_goal_minutes,
            "peak_focus_hour": self.peak_focus_hour,
            "category_totals": dict(self.category_totals),
            "top_apps": [app.to_dict() for app in self.top_apps],
            "daily_breakdown": [day.to_dict() for day in self.daily_breakdown],
            "hourly_focus": [bucket.to_dict() for bucket in self.hourly_focus],
        }
