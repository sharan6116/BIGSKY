"""SQLite database initialization and connection helpers for BigSky AI Data Container."""

from contextlib import contextmanager
import os
import sqlite3
from typing import Iterator

DATABASE_PATH = os.getenv("DATABASE_PATH", "/app/data/bigsky.db")


def get_db_path() -> str:
    """Return the configured SQLite database file path and ensure its directory exists."""
    db_path = os.getenv("DATABASE_PATH", DATABASE_PATH)
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    return db_path


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with row factory and foreign keys."""
    conn = sqlite3.connect(get_db_path(), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create application tables and indexes if they do not already exist."""
    with get_db() as conn:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                sanitized_filename TEXT NOT NULL,
                object_key TEXT NOT NULL UNIQUE,
                bucket TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                etag TEXT,
                uploaded_at TEXT NOT NULL,
                last_modified TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS revoked_tokens (
                jti TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS activity_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                target_name TEXT,
                details TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_files_user_id ON files (user_id);
            CREATE INDEX IF NOT EXISTS idx_files_uploaded_at ON files (uploaded_at DESC);
            CREATE INDEX IF NOT EXISTS idx_activity_user_created ON activity_logs (user_id, created_at DESC);
            """
        )


def log_activity(
    conn: sqlite3.Connection,
    activity_id: str,
    user_id: str,
    action: str,
    target_name: str | None,
    details: str | None,
    created_at: str,
) -> None:
    """Insert an activity log record inside an existing database transaction."""
    conn.execute(
        """
        INSERT INTO activity_logs (id, user_id, action, target_name, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (activity_id, user_id, action, target_name, details, created_at),
    )
