"""Application configuration loaded from environment variables and `.env`."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse common truthy/falsy string representations into a boolean."""
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_positive_int(value: str | None, default: int, minimum: int = 1) -> int:
    """Parse an integer environment variable with a safe lower bound."""
    if value is None:
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime settings for the desktop activity tracker."""

    db_path: Path = Path("data/activity_tracker.db")
    poll_interval_seconds: int = 10
    idle_threshold_seconds: int = 300
    coalesce_gap_seconds: int = 60
    privacy_redact_titles: bool = False
    daily_goal_minutes: int = 240
    web_host: str = "127.0.0.1"
    web_port: int = 8000


def get_settings(
    *,
    env_file: Path | str | None = None,
    db_path_override: Path | str | None = None,
) -> Settings:
    """Load settings from optional `.env` file and process environment."""
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=False)
    else:
        load_dotenv(override=False)

    raw_db = (
        str(db_path_override)
        if db_path_override is not None
        else os.getenv("ACTIVITY_TRACKER_DB_PATH", "data/activity_tracker.db")
    )

    return Settings(
        db_path=Path(raw_db),
        poll_interval_seconds=_parse_positive_int(
            os.getenv("POLL_INTERVAL_SECONDS"), default=10, minimum=1
        ),
        idle_threshold_seconds=_parse_positive_int(
            os.getenv("IDLE_THRESHOLD_SECONDS"), default=300, minimum=5
        ),
        coalesce_gap_seconds=_parse_positive_int(
            os.getenv("COALESCE_GAP_SECONDS"), default=60, minimum=1
        ),
        privacy_redact_titles=_parse_bool(os.getenv("PRIVACY_REDACT_TITLES"), default=False),
        daily_goal_minutes=_parse_positive_int(
            os.getenv("DAILY_GOAL_MINUTES"), default=240, minimum=1
        ),
        web_host=os.getenv("WEB_HOST", "127.0.0.1").strip() or "127.0.0.1",
        web_port=_parse_positive_int(os.getenv("WEB_PORT"), default=8000, minimum=1),
    )
