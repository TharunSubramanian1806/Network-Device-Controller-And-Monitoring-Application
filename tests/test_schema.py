"""Tests for SQLite schema creation, idempotency, and foreign keys."""

import sqlite3
from pathlib import Path

from database.db import close_connection, get_connection
from database.devices import create_device
from database.init_db import initialize_database
from database.schema import TABLE_NAMES


def test_all_five_tables_exist(db_connection: sqlite3.Connection) -> None:
    """All five required controller tables exist after initialization."""
    rows = db_connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%';
        """
    ).fetchall()
    existing_tables = {row["name"] for row in rows}
    assert set(TABLE_NAMES).issubset(existing_tables)


def test_initialization_is_idempotent(temp_db_path: Path) -> None:
    """Running initialize_database repeatedly succeeds and preserves existing data."""
    initialize_database(temp_db_path)
    connection = get_connection(temp_db_path)
    try:
        create_device(connection, device_name="ap-persistent", container_id="cid-1")
        connection.commit()
    finally:
        close_connection(connection)

    initialize_database(temp_db_path)

    connection = get_connection(temp_db_path)
    try:
        row = connection.execute(
            "SELECT device_name FROM devices WHERE device_name = ?;",
            ("ap-persistent",),
        ).fetchone()
        assert row is not None
        assert row["device_name"] == "ap-persistent"
    finally:
        close_connection(connection)


def test_foreign_key_definitions_and_delete_actions(
    db_connection: sqlite3.Connection,
) -> None:
    """Child tables reference devices(device_id) with the expected ON DELETE actions."""
    expected_actions = {
        "ip_allocations": "CASCADE",
        "device_configurations": "CASCADE",
        "device_status": "CASCADE",
        "event_logs": "SET NULL",
    }

    for table_name, expected_on_delete in expected_actions.items():
        fk_rows = db_connection.execute(
            f"PRAGMA foreign_key_list({table_name});"
        ).fetchall()
        assert len(fk_rows) == 1
        fk = fk_rows[0]
        assert fk["table"] == "devices"
        assert fk["from"] == "device_id"
        assert fk["to"] == "device_id"
        assert fk["on_delete"] == expected_on_delete
