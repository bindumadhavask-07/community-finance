"""SQLite database initialization, path resolution, and transaction management."""

from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional, Union

CURRENT_SCHEMA_VERSION = 1
_SCHEMA_SQL_PATH = Path(__file__).with_name("schema.sql")


def get_default_app_data_dir() -> Path:
    """Return a persistent OS-appropriate local data directory (never /tmp)."""
    env_dir = os.environ.get("COMMUNITY_FINANCE_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "CommunityFinance"
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else (home / "AppData" / "Local")
        return base / "CommunityFinance"

    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data).expanduser() if xdg_data else (home / ".local" / "share")
    return base / "CommunityFinance"


def get_default_db_path() -> Path:
    """Return the default SQLite file path inside the persistent application data dir."""
    env_path = os.environ.get("COMMUNITY_FINANCE_DB_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return get_default_app_data_dir() / "community_finance.db"


def open_connection(db_path: Optional[Union[str, Path]] = None) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys and WAL enabled."""
    target = Path(db_path) if db_path is not None else get_default_db_path()
    if str(target) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    if str(target) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def transaction_scope(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Execute a block inside an atomic BEGIN IMMEDIATE / COMMIT / ROLLBACK transaction.

    Supports nested scopes transparently using SQLite SAVEPOINTs.
    """
    if conn.in_transaction:
        sp_name = f"sp_{id(conn)}_{conn.total_changes}"
        conn.execute(f"SAVEPOINT {sp_name};")
        try:
            yield conn
        except Exception:
            try:
                conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name};")
                conn.execute(f"RELEASE SAVEPOINT {sp_name};")
            except sqlite3.Error:
                pass
            raise
        else:
            conn.execute(f"RELEASE SAVEPOINT {sp_name};")
        return

    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT;")


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied schema version, or 0 if uninitialized."""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations';"
    ).fetchone()
    if row is None:
        return 0
    ver_row = conn.execute("SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations;").fetchone()
    return int(ver_row["ver"]) if ver_row else 0


def initialize_connection(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Apply versioned schema to an already-open SQLite connection if not yet initialized."""
    current_version = get_schema_version(conn)
    if current_version < 1:
        schema_sql = _SCHEMA_SQL_PATH.read_text(encoding="utf-8")
        # Strip leading comments/PRAGMA lines handled by open_connection
        statements = []
        for raw_stmt in schema_sql.split(";"):
            lines = [
                ln for ln in raw_stmt.splitlines() if ln.strip() and not ln.strip().startswith("--")
            ]
            cleaned = "\n".join(lines).strip()
            if cleaned and not cleaned.upper().startswith("PRAGMA"):
                statements.append(cleaned)
        with transaction_scope(conn):
            for stmt in statements:
                conn.execute(stmt)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?);",
                (CURRENT_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )
    return conn


def initialize_database(db_path: Optional[Union[str, Path]] = None) -> Path:
    """Create the SQLite database and apply versioned schema if not yet initialized."""
    target = Path(db_path) if db_path is not None else get_default_db_path()
    conn = open_connection(target)
    try:
        initialize_connection(conn)
    finally:
        conn.close()

    return target
