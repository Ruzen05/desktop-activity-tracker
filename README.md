# Desktop Activity Tracker

[![CI](https://img.shields.io/github/actions/workflow/status/Ruzen05/desktop-activity-tracker/ci.yml?branch=main&label=CI)](https://github.com/Ruzen05/desktop-activity-tracker/actions)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLite WAL](https://img.shields.io/badge/SQLite-WAL%20Async-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/wal.html)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A local-first, cross-platform **Desktop Activity Tracker** built with Python 3.11+, async SQLite (WAL mode), Typer + Rich CLI, headless dark-mode Matplotlib charts, and a FastAPI productivity dashboard.

## Architecture

```mermaid
flowchart LR
    A["Window Collector\n(Win32 ctypes / macOS osascript /\nLinux xdotool + psutil fallback)"] --> B["Categorizer\n(Built-in rules + browser title cues\n+ SQLite app_rules overrides)"]
    B --> C["Heartbeat Coalescer\n(Idle cutoff + continuous\nsession merging)"]
    C --> D["SQLite (WAL)\n(app_rules, activity_sessions,\ndaily_goals, schema_migrations)"]
    D --> E["Weekly Charts & Exports\n(Dark-mode Matplotlib PNG,\nMarkdown & CSV reports)"]
    D --> F["FastAPI Dashboard\n(Dark-mode UI + JSON/PNG API)"]
```

## Key Features

- **Cross-Platform Window & Idle Collector** (`services/collector.py`)
  - **Windows**: Native `ctypes.windll.user32` (`GetForegroundWindow`, `GetWindowTextW`, `GetWindowThreadProcessId`, `GetLastInputInfo`) + `psutil.Process`.
  - **macOS**: Safe `subprocess.run(["osascript", ...], shell=False)` frontmost app/title probe + `ioreg -c IOHIDSystem` idle detection.
  - **Linux**: Safe `xdotool` / `xprop` (`shell=False`) + `xprintidle` idle detection.
  - **Headless Fallback**: Automatically falls back to the top non-system `psutil` process when no display server is attached.
- **Idle Cutoff (`IDLE_THRESHOLD_SECONDS`)**: Prevents AFK periods from inflating active work totals.
- **Privacy Redaction (`PRIVACY_REDACT_TITLES`)**: Masks captured window titles with `[REDACTED]` before categorization or persistence.
- **Smart Categorization & Custom Rules** (`services/categorizer.py`):
  - Maps IDEs & terminals (`code.exe`, `pycharm`, `alacritty`, `WindowsTerminal.exe`) to **Deep Work**.
  - Maps work communicators (`slack`, `teams`, `zoom`) vs social tools (`discord`).
  - Inspects browser window titles (`chrome`, `firefox`, `msedge`) to distinguish **Research** (GitHub, docs, Stack Overflow, localhost) from **Entertainment** (YouTube, Netflix, Reddit, Twitch).
  - Supports user-defined overrides via `app_rules` (CLI or REST API).
- **Heartbeat Session Coalescing** (`services/tracker.py`): Merges consecutive heartbeats for the same `(app_name, window_title, category)` within `COALESCE_GAP_SECONDS` instead of creating thousands of per-second rows.
- **Analytics, Exports & Dark-Mode Charts** (`services/reports.py`, `services/charts.py`):
  - Weekly productivity score (`productive_seconds / total_active_seconds * 100`), top apps, category totals, daily breakdown, and peak focus hours.
  - Headless `Agg` Matplotlib dark-mode PNG generators + Markdown & CSV exports.

## Quick Start

### 1. Install with `uv`

```bash
uv sync --dev
```

### 2. Explore with Demo Data

```bash
# Seed 7 days of realistic activity sessions
uv run activity-tracker seed-demo

# View Rich terminal report and export Markdown/CSV
uv run activity-tracker report --days 7 --out-md reports/weekly.md --out-csv reports/weekly.csv

# Generate dark-mode PNG charts
uv run activity-tracker charts --out-dir charts_out

# Launch the dark-mode FastAPI dashboard at http://127.0.0.1:8000
uv run activity-tracker serve
```

## CLI Reference

You can invoke the CLI via `activity-tracker` or `python -m activity_tracker`:

| Command | Description | Example |
| --- | --- | --- |
| `watch` | Continuously sample active windows and coalesce sessions | `uv run activity-tracker watch --interval 10` |
| `sample-once` | Capture and record a single window sample | `uv run activity-tracker sample-once --redact-titles` |
| `seed-demo` | Populate multi-day sample sessions for demos/testing | `uv run activity-tracker seed-demo --days 7 --reset` |
| `report` | Print Rich analytics tables and export Markdown/CSV | `uv run activity-tracker report --days 7 --out-md weekly.md` |
| `charts` | Render `weekly_categories.png`, `top_apps.png`, `hourly_focus.png` | `uv run activity-tracker charts --out-dir charts_out` |
| `rule add` | Add or update a custom app rule | `uv run activity-tracker rule add notion.exe "Deep Work" --productive` |
| `rule list` | List all custom categorization rules | `uv run activity-tracker rule list` |
| `rule remove` | Delete a custom rule by pattern | `uv run activity-tracker rule remove notion.exe` |
| `serve` | Start the FastAPI dashboard and REST API | `uv run activity-tracker serve --host 127.0.0.1 --port 8000` |

## Privacy & Configuration

Copy `.env.example` to `.env` to customize behavior:

```env
ACTIVITY_TRACKER_DB_PATH=data/activity_tracker.db
POLL_INTERVAL_SECONDS=10
IDLE_THRESHOLD_SECONDS=300
COALESCE_GAP_SECONDS=60
PRIVACY_REDACT_TITLES=false
DAILY_GOAL_MINUTES=240
WEB_HOST=127.0.0.1
WEB_PORT=8000
```

When `PRIVACY_REDACT_TITLES=true` (or `--redact-titles` is passed to `watch` / `sample-once`), every captured window title is replaced with `[REDACTED]` before hitting the database. Custom `app_rules` continue to classify applications by executable name without leaking document names, URLs, or meeting titles.

## Web Dashboard & REST API

Start the server with `uv run activity-tracker serve` and visit `http://127.0.0.1:8000`:

- `GET /` — Dark-mode Productivity & App Activity Dashboard
- `GET /api/weekly?days=7` — Weekly productivity score, category totals, daily & hourly breakdowns
- `GET /api/apps?days=7&limit=20` — Top applications ranked by active duration
- `GET /api/rules` / `POST /api/rules` — List or upsert custom categorization rules
- `GET /api/charts/{kind}.png` — Dynamic dark-mode PNG (`categories`, `apps`, or `hourly`)
- `GET /health` — Health check reporting application and SQLite database status

## Docker

```bash
docker build -t desktop-activity-tracker .
docker run --rm -p 8000:8000 -v activity_data:/data desktop-activity-tracker
```

## CI & Verification

GitHub Actions (`.github/workflows/ci.yml`) tests Python `3.11` and `3.12` on every push and pull request using `uv`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

## License

MIT License — Copyright (c) 2026 [Ruzen05](LICENSE).
