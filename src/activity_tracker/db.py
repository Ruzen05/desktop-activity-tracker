"""Async SQLite persistence layer with WAL mode, migrations, and serialized writes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import aiosqlite

from activity_tracker.models import ActivitySession, AppRule, DailyGoal

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(tz=UTC).isoformat()


class Database:
    """Async SQLite repository with schema migrations and serialized write lock."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    async def __aenter__(self) -> Database:
        await self.connect()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.close()

    @property
    def connection(self) -> aiosqlite.Connection:
        """Return the active SQLite connection or raise if uninitialized."""
        if self._conn is None:
            raise RuntimeError("Database is not connected. Call `await db.connect()` first.")
        return self._conn

    async def connect(self) -> None:
        """Open the SQLite connection, apply pragmas, and run pending migrations."""
        if self._conn is not None:
            return
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = await aiosqlite.connect(str(self.db_path))
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL;")
        await conn.execute("PRAGMA foreign_keys=ON;")
        await conn.execute("PRAGMA busy_timeout=5000;")
        self._conn = conn
        await self.run_migrations()

    async def close(self) -> None:
        """Close the SQLite connection if open."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def ping(self) -> bool:
        """Verify database responsiveness with a lightweight query."""
        async with self.connection.execute("SELECT 1;") as cursor:
            row = await cursor.fetchone()
            return row is not None and row[0] == 1

    async def run_migrations(self) -> list[str]:
        """Apply any unapplied SQL files from the migrations directory."""
        async with self._write_lock:
            conn = self.connection
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );
                """
            )
            await conn.commit()

            async with conn.execute("SELECT version FROM schema_migrations;") as cursor:
                applied = {row["version"] for row in await cursor.fetchall()}

            newly_applied: list[str] = []
            for migration_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                version = migration_file.name
                if version in applied:
                    continue
                sql = migration_file.read_text(encoding="utf-8")
                await conn.executescript(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?);",
                    (version, _utc_now_iso()),
                )
                await conn.commit()
                newly_applied.append(version)

            return newly_applied

    # ------------------------------------------------------------------
    # App categorization rules
    # ------------------------------------------------------------------

    async def upsert_rule(self, app_pattern: str, category: str, is_productive: bool) -> AppRule:
        """Insert or update a custom categorization rule."""
        normalized_pattern = app_pattern.strip().lower()
        created_at = _utc_now_iso()
        async with self._write_lock:
            await self.connection.execute(
                """
                INSERT INTO app_rules (app_pattern, category, is_productive, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(app_pattern) DO UPDATE SET
                    category = excluded.category,
                    is_productive = excluded.is_productive,
                    created_at = excluded.created_at;
                """,
                (normalized_pattern, category.strip(), int(is_productive), created_at),
            )
            await self.connection.commit()
        return AppRule(
            app_pattern=normalized_pattern,
            category=category.strip(),
            is_productive=bool(is_productive),
            created_at=created_at,
        )

    async def list_rules(self) -> list[AppRule]:
        """Return all user-defined categorization rules sorted by pattern."""
        async with self.connection.execute(
            "SELECT app_pattern, category, is_productive, created_at "
            "FROM app_rules ORDER BY app_pattern ASC;"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            AppRule(
                app_pattern=row["app_pattern"],
                category=row["category"],
                is_productive=bool(row["is_productive"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def delete_rule(self, app_pattern: str) -> bool:
        """Delete a categorization rule by pattern, returning True if deleted."""
        normalized = app_pattern.strip().lower()
        async with self._write_lock:
            cursor = await self.connection.execute(
                "DELETE FROM app_rules WHERE app_pattern = ?;",
                (normalized,),
            )
            await self.connection.commit()
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Activity sessions
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_session(row: aiosqlite.Row) -> ActivitySession:
        return ActivitySession(
            id=int(row["id"]),
            app_name=row["app_name"],
            window_title=row["window_title"],
            category=row["category"],
            is_productive=bool(row["is_productive"]),
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            duration_seconds=int(row["duration_seconds"]),
            session_date=row["session_date"],
        )

    async def get_latest_session(self, session_date: str) -> ActivitySession | None:
        """Fetch the most recent activity session for the given ISO date."""
        async with self.connection.execute(
            """
            SELECT id, app_name, window_title, category, is_productive,
                   started_at, ended_at, duration_seconds, session_date
            FROM activity_sessions
            WHERE session_date = ?
            ORDER BY ended_at DESC, id DESC
            LIMIT 1;
            """,
            (session_date,),
        ) as cursor:
            row = await cursor.fetchone()
        return self._row_to_session(row) if row is not None else None

    async def insert_session(
        self,
        *,
        app_name: str,
        window_title: str,
        category: str,
        is_productive: bool,
        started_at: str,
        ended_at: str,
        duration_seconds: int,
        session_date: str,
    ) -> ActivitySession:
        """Insert a new activity session row and return the persisted record."""
        async with self._write_lock:
            cursor = await self.connection.execute(
                """
                INSERT INTO activity_sessions (
                    app_name, window_title, category, is_productive,
                    started_at, ended_at, duration_seconds, session_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    app_name,
                    window_title,
                    category,
                    int(is_productive),
                    started_at,
                    ended_at,
                    max(0, int(duration_seconds)),
                    session_date,
                ),
            )
            await self.connection.commit()
            row_id = int(cursor.lastrowid)

        return ActivitySession(
            id=row_id,
            app_name=app_name,
            window_title=window_title,
            category=category,
            is_productive=bool(is_productive),
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=max(0, int(duration_seconds)),
            session_date=session_date,
        )

    async def extend_session(
        self,
        *,
        session_id: int,
        ended_at: str,
        duration_seconds: int,
    ) -> ActivitySession:
        """Update an existing session's end timestamp and total duration."""
        async with self._write_lock:
            await self.connection.execute(
                """
                UPDATE activity_sessions
                SET ended_at = ?, duration_seconds = ?
                WHERE id = ?;
                """,
                (ended_at, max(0, int(duration_seconds)), session_id),
            )
            await self.connection.commit()

        async with self.connection.execute(
            """
            SELECT id, app_name, window_title, category, is_productive,
                   started_at, ended_at, duration_seconds, session_date
            FROM activity_sessions
            WHERE id = ?;
            """,
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            raise KeyError(f"Activity session {session_id} not found")
        return self._row_to_session(row)

    async def list_sessions(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[ActivitySession]:
        """List activity sessions filtered optionally by inclusive ISO date bounds."""
        clauses: list[str] = []
        params: list[str] = []
        if start_date is not None:
            clauses.append("session_date >= ?")
            params.append(start_date)
        if end_date is not None:
            clauses.append("session_date <= ?")
            params.append(end_date)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT id, app_name, window_title, category, is_productive,
                   started_at, ended_at, duration_seconds, session_date
            FROM activity_sessions
            {where_sql}
            ORDER BY started_at ASC, id ASC;
        """
        async with self.connection.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_session(row) for row in rows]

    async def clear_sessions(self) -> int:
        """Delete all recorded activity sessions, returning the number deleted."""
        async with self._write_lock:
            cursor = await self.connection.execute("DELETE FROM activity_sessions;")
            await self.connection.commit()
            return cursor.rowcount

    # ------------------------------------------------------------------
    # Daily goals
    # ------------------------------------------------------------------

    async def upsert_daily_goal(self, goal_date: str, target_productive_minutes: int) -> DailyGoal:
        """Create or update the productive-minutes target for a calendar date."""
        updated_at = _utc_now_iso()
        target = max(1, int(target_productive_minutes))
        async with self._write_lock:
            await self.connection.execute(
                """
                INSERT INTO daily_goals (goal_date, target_productive_minutes, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(goal_date) DO UPDATE SET
                    target_productive_minutes = excluded.target_productive_minutes,
                    updated_at = excluded.updated_at;
                """,
                (goal_date, target, updated_at),
            )
            await self.connection.commit()
        return DailyGoal(
            goal_date=goal_date,
            target_productive_minutes=target,
            updated_at=updated_at,
        )

    async def get_daily_goal(self, goal_date: str) -> DailyGoal | None:
        """Return the configured daily goal for a date, if present."""
        async with self.connection.execute(
            "SELECT goal_date, target_productive_minutes, updated_at "
            "FROM daily_goals WHERE goal_date = ?;",
            (goal_date,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return DailyGoal(
            goal_date=row["goal_date"],
            target_productive_minutes=int(row["target_productive_minutes"]),
            updated_at=row["updated_at"],
        )
