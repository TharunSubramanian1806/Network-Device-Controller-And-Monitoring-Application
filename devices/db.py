"""Independent SQLite connection management for a simulated AP device."""

import os
from pathlib import Path
import sqlite3

DEFAULT_DEVICE_DB_PATH = Path("/data/device.db")
DEVICE_DB_PATH_ENV_VAR = "DEVICE_DB_PATH"
DEFAULT_DEVICE_DB_TIMEOUT = 10.0


class DeviceDatabaseError(sqlite3.Error):
    """Raised when a device's local SQLite connection fails."""


def resolve_device_db_path(db_path: str | Path | None = None) -> str | Path:
    """Resolve the local SQLite database path for this simulated device."""
    if db_path is not None:
        return db_path if str(db_path) == ":memory:" else Path(db_path)

    env_path = os.environ.get(DEVICE_DB_PATH_ENV_VAR)
    if env_path:
        return env_path if env_path == ":memory:" else Path(env_path)

    return DEFAULT_DEVICE_DB_PATH


def get_device_connection(
    db_path: str | Path | None = None,
    timeout: float = DEFAULT_DEVICE_DB_TIMEOUT,
    isolation_level: str | None = "",
) -> sqlite3.Connection:
    """Open a SQLite connection to the device's own local database."""
    target = resolve_device_db_path(db_path)
    connection: sqlite3.Connection | None = None

    try:
        if isinstance(target, Path):
            target.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            target,
            timeout=timeout,
            isolation_level=isolation_level,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON;")
        return connection
    except (OSError, sqlite3.Error) as exc:
        if connection is not None:
            connection.close()
        raise DeviceDatabaseError(
            f"Failed to connect to device SQLite database at '{target}': {exc}"
        ) from exc


def close_device_connection(connection: sqlite3.Connection | None) -> None:
    """Close a device SQLite connection if open."""
    if connection is not None:
        connection.close()
