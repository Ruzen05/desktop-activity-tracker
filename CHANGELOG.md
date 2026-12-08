# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-08

### Added
- Initial release of `desktop-activity-tracker` (`activity_tracker` package).
- Async SQLite storage with WAL mode, foreign keys, `schema_migrations`, and serialized write lock (`001_initial.sql`).
- Cross-platform active window & idle detector (`ctypes` on Windows, `osascript`/`ioreg` on macOS, `xdotool`/`xprop`/`xprintidle` on Linux, plus `psutil` fallback and `PRIVACY_REDACT_TITLES`).
- Built-in rule-based categorizer with title cues for browsers and custom `app_rules` overrides.
- Heartbeat session coalescer (`record_heartbeat`) with idle cutoff and configurable gap tolerance.
- Weekly analytics engine with productivity score, top apps, category totals, daily breakdown, peak focus hours, and Markdown/CSV exports.
- Headless dark-mode `matplotlib` (`Agg`) PNG chart generators (weekly categories, top apps, hourly focus).
- Typer + Rich CLI (`watch`, `sample-once`, `seed-demo`, `report`, `charts`, `rule add|list|remove`, `serve`).
- FastAPI dark-mode dashboard and REST API (`/`, `/api/weekly`, `/api/apps`, `/api/rules`, `/api/charts/{kind}.png`, `/health`).
