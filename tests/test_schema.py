"""Tests for SQLite schema creation, idempotency, and foreign keys."""

import sqlite3
from pathlib import Path

import pytest

from database.db import close_connection, get_connection
from database.devices import create_device
from database.init_db import initialize_database
from database.schema import TABLE_NAMES, migrate_ip_allocations_table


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


def test_ip_allocations_schema_has_released_at_and_partial_unique_indexes(
    db_connection: sqlite3.Connection,
) -> None:
    """ip_allocations has released_at and partial unique indexes for active records."""
    columns = {
        row["name"]
        for row in db_connection.execute("PRAGMA table_info(ip_allocations);").fetchall()
    }
    assert "released_at" in columns

    indexes = db_connection.execute("PRAGMA index_list(ip_allocations);").fetchall()
    index_names = {row["name"] for row in indexes}
    assert "uq_ip_allocations_active_device" in index_names
    assert "uq_ip_allocations_active_ip" in index_names
    assert not any(row["origin"] == "u" for row in indexes)


def test_migrate_day1_ip_allocations_preserves_data(temp_db_path: Path) -> None:
    """Migrating a Day 1 database preserves existing records and enables history/reuse."""
    legacy_conn = sqlite3.connect(temp_db_path)
    try:
        legacy_conn.execute("PRAGMA foreign_keys = ON;")
        legacy_conn.executescript(
            """
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_name TEXT NOT NULL UNIQUE,
                container_id TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE ip_allocations (
                allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ip_address TEXT NOT NULL UNIQUE,
                allocation_status TEXT NOT NULL
                    CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE device_configurations (
                config_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ssid TEXT,
                channel INTEGER,
                tx_power_dbm REAL,
                channel_width_mhz INTEGER,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE device_status (
                device_id INTEGER PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
                last_heartbeat TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE event_logs (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER,
                event_type TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE SET NULL
            );

            INSERT INTO devices (device_id, device_name, container_id)
            VALUES (1, 'ap-1', 'cid-1'), (2, 'ap-2', 'cid-2');

            INSERT INTO ip_allocations (
                allocation_id, device_id, ip_address, allocation_status, allocated_at
            ) VALUES
                (10, 1, '192.168.10.100', 'ALLOCATED', '2026-12-14 10:00:00'),
                (42, 2, '192.168.10.101', 'RELEASED', '2026-12-14 09:00:00');
            """
        )
        legacy_conn.commit()
    finally:
        legacy_conn.close()

    initialize_database(temp_db_path)

    migrated_conn = get_connection(temp_db_path)
    try:
        rows = migrated_conn.execute(
            """
            SELECT allocation_id, device_id, ip_address, allocation_status,
                   allocated_at, released_at
            FROM ip_allocations
            ORDER BY allocation_id ASC;
            """
        ).fetchall()
        assert len(rows) == 2
        assert dict(rows[0]) == {
            "allocation_id": 10,
            "device_id": 1,
            "ip_address": "192.168.10.100",
            "allocation_status": "ALLOCATED",
            "allocated_at": "2026-12-14 10:00:00",
            "released_at": None,
        }
        assert dict(rows[1]) == {
            "allocation_id": 42,
            "device_id": 2,
            "ip_address": "192.168.10.101",
            "allocation_status": "RELEASED",
            "allocated_at": "2026-12-14 09:00:00",
            "released_at": None,
        }

        # Device 2 (previously RELEASED) can now receive a new ALLOCATED row
        # reusing the same released IP address while preserving row 42.
        migrated_conn.execute(
            """
            INSERT INTO ip_allocations (device_id, ip_address, allocation_status)
            VALUES (2, '192.168.10.101', 'ALLOCATED');
            """
        )
        migrated_conn.commit()

        # Partial unique index still blocks duplicate active allocation for device 1.
        with pytest.raises(sqlite3.IntegrityError):
            migrated_conn.execute(
                """
                INSERT INTO ip_allocations (device_id, ip_address, allocation_status)
                VALUES (1, '192.168.10.102', 'ALLOCATED');
                """
            )
        migrated_conn.rollback()
    finally:
        close_connection(migrated_conn)


def test_already_migrated_schema_with_both_partial_indexes_is_not_rebuilt(
    temp_db_path: Path,
) -> None:
    """An already-migrated schema with both partial indexes skips table rebuild."""
    initialize_database(temp_db_path)
    conn = get_connection(temp_db_path)
    try:
        dev1 = create_device(conn, "ap-1", "cid-1")
        conn.execute(
            """
            INSERT INTO ip_allocations (
                allocation_id, device_id, ip_address, allocation_status,
                allocated_at, released_at
            ) VALUES (7, ?, '192.168.10.100', 'RELEASED',
                      '2026-12-14 08:00:00', '2026-12-14 09:00:00');
            """,
            (dev1,),
        )
        conn.commit()
        assert migrate_ip_allocations_table(conn) is False
    finally:
        close_connection(conn)

    initialize_database(temp_db_path)

    verify_conn = get_connection(temp_db_path)
    try:
        row = verify_conn.execute(
            "SELECT * FROM ip_allocations WHERE allocation_id = 7;"
        ).fetchone()
        assert row is not None
        assert row["released_at"] == "2026-12-14 09:00:00"
        index_names = {
            r["name"]
            for r in verify_conn.execute("PRAGMA index_list(ip_allocations);").fetchall()
        }
        assert "uq_ip_allocations_active_device" in index_names
        assert "uq_ip_allocations_active_ip" in index_names
    finally:
        close_connection(verify_conn)


def test_already_migrated_schema_missing_one_partial_index_recreates_index_only(
    temp_db_path: Path,
) -> None:
    """Missing partial index is recreated without rebuilding table or losing records."""
    initialize_database(temp_db_path)
    conn = get_connection(temp_db_path)
    try:
        dev1 = create_device(conn, "ap-1", "cid-1")
        conn.execute(
            """
            INSERT INTO ip_allocations (
                allocation_id, device_id, ip_address, allocation_status,
                allocated_at, released_at
            ) VALUES (15, ?, '192.168.10.105', 'RELEASED',
                      '2026-12-14 08:00:00', '2026-12-14 09:30:00');
            """,
            (dev1,),
        )
        conn.execute("DROP INDEX uq_ip_allocations_active_ip;")
        conn.commit()
        assert migrate_ip_allocations_table(conn) is False
    finally:
        close_connection(conn)

    initialize_database(temp_db_path)

    verify_conn = get_connection(temp_db_path)
    try:
        index_names = {
            r["name"]
            for r in verify_conn.execute("PRAGMA index_list(ip_allocations);").fetchall()
        }
        assert "uq_ip_allocations_active_device" in index_names
        assert "uq_ip_allocations_active_ip" in index_names

        row = verify_conn.execute(
            "SELECT * FROM ip_allocations WHERE allocation_id = 15;"
        ).fetchone()
        assert row is not None
        assert row["ip_address"] == "192.168.10.105"
        assert row["released_at"] == "2026-12-14 09:30:00"
    finally:
        close_connection(verify_conn)


def test_migration_idempotency_preserves_allocation_ids_across_repeated_runs(
    temp_db_path: Path,
) -> None:
    """Repeated initialize_database calls do not re-run migration or alter IDs."""
    legacy_conn = sqlite3.connect(temp_db_path)
    try:
        legacy_conn.executescript(
            """
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_name TEXT NOT NULL UNIQUE,
                container_id TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE ip_allocations (
                allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ip_address TEXT NOT NULL UNIQUE,
                allocation_status TEXT NOT NULL
                    CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            INSERT INTO devices (device_id, device_name, container_id)
            VALUES (1, 'ap-1', 'cid-1');
            INSERT INTO ip_allocations (
                allocation_id, device_id, ip_address, allocation_status
            ) VALUES (25, 1, '192.168.10.125', 'ALLOCATED');
            """
        )
        legacy_conn.commit()
    finally:
        legacy_conn.close()

    initialize_database(temp_db_path)
    initialize_database(temp_db_path)
    initialize_database(temp_db_path)

    conn = get_connection(temp_db_path)
    try:
        assert migrate_ip_allocations_table(conn) is False
        rows = conn.execute("SELECT * FROM ip_allocations;").fetchall()
        assert len(rows) == 1
        assert rows[0]["allocation_id"] == 25
        assert rows[0]["ip_address"] == "192.168.10.125"
    finally:
        close_connection(conn)


def test_migration_does_not_overwrite_existing_staging_table(
    temp_db_path: Path,
) -> None:
    """Migration fails safely and rolls back if ip_allocations_new already exists."""
    legacy_conn = sqlite3.connect(temp_db_path)
    try:
        legacy_conn.executescript(
            """
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_name TEXT NOT NULL UNIQUE,
                container_id TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE ip_allocations (
                allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ip_address TEXT NOT NULL UNIQUE,
                allocation_status TEXT NOT NULL
                    CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE ip_allocations_new (marker TEXT);
            INSERT INTO ip_allocations_new (marker) VALUES ('preserve-me');
            INSERT INTO devices (device_id, device_name, container_id)
            VALUES (1, 'ap-1', 'cid-1');
            INSERT INTO ip_allocations (
                allocation_id, device_id, ip_address, allocation_status
            ) VALUES (5, 1, '192.168.10.105', 'ALLOCATED');
            """
        )
        legacy_conn.commit()
    finally:
        legacy_conn.close()

    with pytest.raises(sqlite3.OperationalError):
        initialize_database(temp_db_path)

    verify_conn = get_connection(temp_db_path)
    try:
        marker = verify_conn.execute(
            "SELECT marker FROM ip_allocations_new;"
        ).fetchone()
        assert marker is not None
        assert marker["marker"] == "preserve-me"
        row = verify_conn.execute(
            "SELECT allocation_id FROM ip_allocations;"
        ).fetchone()
        assert row is not None
        assert row["allocation_id"] == 5
    finally:
        close_connection(verify_conn)


def test_migration_rolls_back_on_foreign_key_violation(temp_db_path: Path) -> None:
    """Migration aborts and rolls back if PRAGMA foreign_key_check finds violations."""
    corrupt_conn = sqlite3.connect(temp_db_path)
    try:
        corrupt_conn.execute("PRAGMA foreign_keys = OFF;")
        corrupt_conn.executescript(
            """
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_name TEXT NOT NULL UNIQUE,
                container_id TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE ip_allocations (
                allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ip_address TEXT NOT NULL UNIQUE,
                allocation_status TEXT NOT NULL
                    CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            INSERT INTO ip_allocations (device_id, ip_address, allocation_status)
            VALUES (999, '192.168.10.120', 'ALLOCATED');
            """
        )
        corrupt_conn.commit()
    finally:
        corrupt_conn.close()

    with pytest.raises(sqlite3.IntegrityError):
        initialize_database(temp_db_path)

    verify_conn = sqlite3.connect(temp_db_path)
    try:
        tables = {
            row[0]
            for row in verify_conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table';"
            ).fetchall()
        }
        assert "ip_allocations" in tables
        assert "ip_allocations_new" not in tables

        columns = {
            row[1]
            for row in verify_conn.execute("PRAGMA table_info(ip_allocations);").fetchall()
        }
        assert "released_at" not in columns
        count = verify_conn.execute("SELECT COUNT(*) FROM ip_allocations;").fetchone()[0]
        assert count == 1
    finally:
        verify_conn.close()
