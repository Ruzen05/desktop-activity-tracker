# Contributing to desktop-activity-tracker

Thank you for your interest in contributing! We welcome bug reports, documentation improvements, new categorizer rules, and feature pull requests.

## Development Setup

1. Install [uv](https://docs.astral.sh/uv/) and Python 3.11 or 3.12.
2. Clone the repository and sync dependencies:
   ```bash
   uv sync --dev
   ```
3. Run the linter, formatter check, and test suite:
   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run pytest -v
   ```

## Code Standards

- **Formatting & Linting**: All code must pass `ruff check .` and `ruff format --check .`.
- **Typing & Docstrings**: Use Python 3.11+ type annotations (`X | Y`, `list[...]`, `dict[...]`) and concise docstrings on public classes and functions.
- **No `shell=True`**: All subprocess invocations must use explicit argument lists with `shell=False`.
- **Async SQLite**: All database mutations must go through `Database` with its serialized write lock.
- **Tests**: Add or update unit tests under `tests/` for every new feature or bug fix. Mock OS-level window probes rather than relying on a live desktop display in CI.

## Submitting a Pull Request

1. Create a feature branch from `main`.
2. Ensure all checks pass locally (`ruff check`, `ruff format --check`, `pytest`).
3. Open a pull request describing the change, motivation, and test coverage.
