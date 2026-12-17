"""Tests for SQLite schema creation, idempotency, and foreign keys."""

import sqlite3
from pathlib import Path

import pytest

from database.db import close_connection, get_connection
from database.devices import create_device
from database.init_db import initialize_database
from database.schema import TABLE_NAMES, remove_ipam_schema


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
        "device_configurations": "CASCADE",
        "device_status": "CASCADE",
        "device_status_history": "CASCADE",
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


def test_ip_allocations_table_is_absent_in_fresh_schema(
    db_connection: sqlite3.Connection,
) -> None:
    """Fresh controller databases do not create the legacy ip_allocations table."""
    row = db_connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ip_allocations';"
    ).fetchone()
    assert row is None


def test_remove_ipam_schema_preserves_devices_configs_status_and_events(
    temp_db_path: Path,
) -> None:
    """Migrating an existing IPAM database drops ip_allocations safely without data loss."""
    legacy_conn = sqlite3.connect(temp_db_path)
    try:
        legacy_conn.execute("PRAGMA foreign_keys = ON;")
        legacy_conn.executescript(
            """
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_name TEXT NOT NULL UNIQUE,
                container_id TEXT UNIQUE,
                device_uid TEXT,
                management_ip TEXT,
                grpc_port INTEGER NOT NULL DEFAULT 50051,
                mac_address TEXT,
                location TEXT,
                device_type TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE ip_allocations (
                allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                ip_address TEXT NOT NULL,
                allocation_status TEXT NOT NULL CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                released_at TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE UNIQUE INDEX uq_ip_allocations_active_device
                ON ip_allocations (device_id) WHERE allocation_status = 'ALLOCATED';
            CREATE UNIQUE INDEX uq_ip_allocations_active_ip
                ON ip_allocations (ip_address) WHERE allocation_status = 'ALLOCATED';
            CREATE TABLE device_configurations (
                config_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL UNIQUE,
                ssid TEXT,
                channel INTEGER,
                tx_power_dbm REAL,
                channel_width_mhz INTEGER,
                mac_address TEXT,
                vlan_id INTEGER,
                location TEXT,
                device_type TEXT,
                desired_version INTEGER NOT NULL DEFAULT 0,
                applied_version INTEGER NOT NULL DEFAULT 0,
                sync_status TEXT NOT NULL DEFAULT 'OUT_OF_SYNC'
                    CHECK (sync_status IN ('SYNCED', 'OUT_OF_SYNC', 'DEVICE_UNREACHABLE')),
                last_sync_error TEXT,
                last_synced_at TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE device_status (
                device_id INTEGER PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
                last_heartbeat TIMESTAMP,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                last_status_change TIMESTAMP,
                FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
            );
            CREATE TABLE device_status_history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL CHECK (new_status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
                reason TEXT,
                recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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

            INSERT INTO devices (
                device_id, device_name, container_id, device_uid, management_ip, grpc_port
            ) VALUES (1, 'ap-1', 'ap-01', 'ap-01', '172.28.0.11', 50051);
            INSERT INTO ip_allocations (device_id, ip_address, allocation_status)
            VALUES (1, '192.168.10.100', 'ALLOCATED');
            INSERT INTO device_configurations (device_id, ssid, desired_version, applied_version, sync_status)
            VALUES (1, 'Campus-WLAN', 1, 1, 'SYNCED');
            INSERT INTO device_status (device_id, status, consecutive_failures)
            VALUES (1, 'ONLINE', 0);
            INSERT INTO device_status_history (device_id, previous_status, new_status, reason)
            VALUES (1, NULL, 'ONLINE', 'Onboarded');
            INSERT INTO event_logs (device_id, event_type, message) VALUES
                (1, 'DEVICE_ONBOARDED', 'Onboarded ap-1'),
                (1, 'IP_ALLOCATED', 'Allocated IP 192.168.10.100 to device 1.'),
                (1, 'IP_RELEASED', 'Released IP 192.168.10.100 from device 1.');
            """
        )
        legacy_conn.commit()
    finally:
        legacy_conn.close()

    initialize_database(temp_db_path)
    initialize_database(temp_db_path)

    conn = get_connection(temp_db_path)
    try:
        assert remove_ipam_schema(conn) is False
        table_names = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table';"
            ).fetchall()
        }
        assert "ip_allocations" not in table_names

        dev = conn.execute("SELECT * FROM devices WHERE device_id = 1;").fetchone()
        assert dev is not None
        assert dev["management_ip"] == "172.28.0.11"

        cfg = conn.execute(
            "SELECT * FROM device_configurations WHERE device_id = 1;"
        ).fetchone()
        assert cfg is not None
        assert cfg["ssid"] == "Campus-WLAN"

        status_row = conn.execute(
            "SELECT * FROM device_status WHERE device_id = 1;"
        ).fetchone()
        assert status_row is not None
        assert status_row["status"] == "ONLINE"

        history_rows = conn.execute(
            "SELECT * FROM device_status_history WHERE device_id = 1;"
        ).fetchall()
        assert len(history_rows) == 1

        events = conn.execute(
            "SELECT event_type FROM event_logs ORDER BY event_id ASC;"
        ).fetchall()
        assert [row["event_type"] for row in events] == ["DEVICE_ONBOARDED"]
    finally:
        close_connection(conn)
