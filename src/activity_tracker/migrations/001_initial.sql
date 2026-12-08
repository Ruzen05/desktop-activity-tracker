-- Initial schema for desktop-activity-tracker

CREATE TABLE IF NOT EXISTS app_rules (
    app_pattern TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    is_productive INTEGER NOT NULL CHECK (is_productive IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_name TEXT NOT NULL,
    window_title TEXT NOT NULL,
    category TEXT NOT NULL,
    is_productive INTEGER NOT NULL CHECK (is_productive IN (0, 1)),
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL CHECK (duration_seconds >= 0),
    session_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_goals (
    goal_date TEXT PRIMARY KEY,
    target_productive_minutes INTEGER NOT NULL CHECK (target_productive_minutes > 0),
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_activity_sessions_date
    ON activity_sessions (session_date);

CREATE INDEX IF NOT EXISTS idx_activity_sessions_app
    ON activity_sessions (app_name);

CREATE INDEX IF NOT EXISTS idx_activity_sessions_category
    ON activity_sessions (category);

CREATE INDEX IF NOT EXISTS idx_activity_sessions_started
    ON activity_sessions (started_at);
