"""Shared SQLite transaction helpers for controller services."""

from collections.abc import Callable
from pathlib import Path
import sqlite3
from typing import TypeVar

from controller.exceptions import ControllerDatabaseError, ControllerError
from database.db import DEFAULT_TIMEOUT_SECONDS, close_connection, get_connection

_T = TypeVar("_T")


def _safe_rollback(connection: sqlite3.Connection) -> None:
    """Roll back an active transaction without masking the original exception."""
    try:
        if connection.in_transaction:
            connection.execute("ROLLBACK;")
    except sqlite3.Error:
        pass


def run_write_tx(
    db_path: str | Path | None,
    operation: Callable[[sqlite3.Connection], _T],
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> _T:
    """Execute a controller write operation inside an explicit BEGIN IMMEDIATE tx."""
    connection: sqlite3.Connection | None = None
    try:
        connection = get_connection(
            db_path=db_path,
            timeout=timeout,
            isolation_level=None,
        )
        connection.execute("BEGIN IMMEDIATE;")
        result = operation(connection)
        connection.execute("COMMIT;")
        return result
    except ControllerError:
        if connection is not None:
            _safe_rollback(connection)
        raise
    except sqlite3.Error as exc:
        if connection is not None:
            _safe_rollback(connection)
        raise ControllerDatabaseError(f"Database write failed: {exc}") from exc
    except Exception:
        if connection is not None:
            _safe_rollback(connection)
        raise
    finally:
        close_connection(connection)


def run_read_tx(
    db_path: str | Path | None,
    operation: Callable[[sqlite3.Connection], _T],
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> _T:
    """Execute a controller read operation on a fresh connection."""
    connection: sqlite3.Connection | None = None
    try:
        connection = get_connection(
            db_path=db_path,
            timeout=timeout,
            isolation_level="",
        )
        return operation(connection)
    except ControllerError:
        raise
    except sqlite3.Error as exc:
        raise ControllerDatabaseError(f"Database read failed: {exc}") from exc
    finally:
        close_connection(connection)
