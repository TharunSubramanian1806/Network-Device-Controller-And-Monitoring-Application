"""SQLite database connection utilities for the Wireless Controller."""

import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "wireless_controller.db"
DB_PATH_ENV_VAR = "WIRELESS_CONTROLLER_DB_PATH"
DEFAULT_TIMEOUT_SECONDS = 10.0


class DatabaseConnectionError(sqlite3.Error):
    """Raised when a SQLite database connection cannot be established."""


def resolve_db_path(db_path: str | Path | None = None) -> str | Path:
    """Resolve the target SQLite database path.

    Priority: explicit argument -> environment variable -> default DB_PATH.
    """
    if db_path is not None:
        return db_path if str(db_path) == ":memory:" else Path(db_path)

    env_path = os.environ.get(DB_PATH_ENV_VAR)
    if env_path:
        return env_path if env_path == ":memory:" else Path(env_path)

    return DB_PATH


def get_connection(
    db_path: str | Path | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    isolation_level: str | None = "",
) -> sqlite3.Connection:
    """Create and configure a SQLite connection.

    Enables foreign key constraint enforcement and row access by column name.
    """
    target_path = resolve_db_path(db_path)
    connection: sqlite3.Connection | None = None

    try:
        if isinstance(target_path, Path):
            target_path.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(
            target_path,
            timeout=timeout,
            isolation_level=isolation_level,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON;")
        return connection
    except (OSError, sqlite3.Error) as exc:
        if connection is not None:
            connection.close()
        raise DatabaseConnectionError(
            f"Failed to connect to SQLite database at '{target_path}': {exc}"
        ) from exc


def close_connection(connection: sqlite3.Connection | None) -> None:
    """Safely close a SQLite connection if it is open."""
    if connection is not None:
        connection.close()
