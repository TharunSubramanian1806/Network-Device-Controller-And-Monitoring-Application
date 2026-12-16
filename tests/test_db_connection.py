"""Tests for SQLite connection configuration and error handling."""

import sqlite3
from pathlib import Path

import pytest

from database.db import (
    DB_PATH,
    DatabaseConnectionError,
    close_connection,
    get_connection,
    resolve_db_path,
)


def test_connection_succeeds_on_temp_database(temp_db_path: Path) -> None:
    """get_connection creates and connects to a temporary SQLite database."""
    assert temp_db_path != DB_PATH
    connection = get_connection(temp_db_path)
    try:
        assert isinstance(connection, sqlite3.Connection)
        assert temp_db_path.exists()
    finally:
        close_connection(connection)


def test_connection_uses_row_factory(temp_db_path: Path) -> None:
    """Connections are configured for row access by column name."""
    connection = get_connection(temp_db_path)
    try:
        assert connection.row_factory is sqlite3.Row
        row = connection.execute("SELECT 42 AS answer;").fetchone()
        assert row["answer"] == 42
    finally:
        close_connection(connection)


def test_connection_enables_foreign_keys(temp_db_path: Path) -> None:
    """PRAGMA foreign_keys is enabled on every new connection."""
    connection = get_connection(temp_db_path)
    try:
        row = connection.execute("PRAGMA foreign_keys;").fetchone()
        assert row[0] == 1
    finally:
        close_connection(connection)


def test_resolve_db_path_respects_env_var(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Environment variable overrides default DB path when no argument is passed."""
    override_path = tmp_path / "env_override.db"
    monkeypatch.setenv("WIRELESS_CONTROLLER_DB_PATH", str(override_path))
    assert resolve_db_path() == override_path


def test_connection_error_when_parent_is_regular_file(tmp_path: Path) -> None:
    """Invalid database path raises DatabaseConnectionError cleanly."""
    blocking_file = tmp_path / "not_a_directory"
    blocking_file.write_text("occupied", encoding="utf-8")
    invalid_db_path = blocking_file / "controller.db"

    with pytest.raises(DatabaseConnectionError):
        get_connection(invalid_db_path)


def test_connection_supports_explicit_isolation_and_timeout(temp_db_path: Path) -> None:
    """get_connection accepts explicit timeout and isolation_level parameters."""
    connection = get_connection(temp_db_path, timeout=15.0, isolation_level=None)
    try:
        assert connection.isolation_level is None
        connection.execute("BEGIN IMMEDIATE;")
        assert connection.in_transaction is True
        connection.execute("ROLLBACK;")
        assert connection.in_transaction is False
    finally:
        close_connection(connection)
