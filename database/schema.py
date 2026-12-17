"""SQLite database schema definitions for the Wireless Controller."""

import sqlite3

TABLE_NAMES = (
    "devices",
    "device_configurations",
    "device_status",
    "device_status_history",
    "event_logs",
)

CREATE_DEVICES_TABLE = """
CREATE TABLE IF NOT EXISTS devices (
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
"""

CREATE_DEVICES_UID_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_device_uid
    ON devices (device_uid)
    WHERE device_uid IS NOT NULL;
"""

CREATE_DEVICES_IP_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_devices_management_ip
    ON devices (management_ip)
    WHERE management_ip IS NOT NULL;
"""

CREATE_DEVICE_CONFIGURATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS device_configurations (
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
"""

CREATE_DEVICE_STATUS_TABLE = """
CREATE TABLE IF NOT EXISTS device_status (
    device_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
    last_heartbeat TIMESTAMP,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_status_change TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
);
"""

CREATE_DEVICE_STATUS_HISTORY_TABLE = """
CREATE TABLE IF NOT EXISTS device_status_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL CHECK (new_status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
    reason TEXT,
    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
);
"""

CREATE_EVENT_LOGS_TABLE = """
CREATE TABLE IF NOT EXISTS event_logs (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE SET NULL
);
"""

SCHEMA_STATEMENTS = (
    CREATE_DEVICES_TABLE,
    CREATE_DEVICE_CONFIGURATIONS_TABLE,
    CREATE_DEVICE_STATUS_TABLE,
    CREATE_DEVICE_STATUS_HISTORY_TABLE,
    CREATE_EVENT_LOGS_TABLE,
)

INDEX_STATEMENTS = (
    CREATE_DEVICES_UID_INDEX,
    CREATE_DEVICES_IP_INDEX,
)

_ADD_COLUMN_MIGRATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "devices": (
        ("device_uid", "TEXT"),
        ("management_ip", "TEXT"),
        ("grpc_port", "INTEGER NOT NULL DEFAULT 50051"),
        ("mac_address", "TEXT"),
        ("location", "TEXT"),
        ("device_type", "TEXT"),
    ),
    "device_configurations": (
        ("mac_address", "TEXT"),
        ("vlan_id", "INTEGER"),
        ("location", "TEXT"),
        ("device_type", "TEXT"),
        ("desired_version", "INTEGER NOT NULL DEFAULT 0"),
        ("applied_version", "INTEGER NOT NULL DEFAULT 0"),
        (
            "sync_status",
            "TEXT NOT NULL DEFAULT 'OUT_OF_SYNC' "
            "CHECK (sync_status IN ('SYNCED', 'OUT_OF_SYNC', 'DEVICE_UNREACHABLE'))",
        ),
        ("last_sync_error", "TEXT"),
        ("last_synced_at", "TIMESTAMP"),
    ),
    "device_status": (
        ("consecutive_failures", "INTEGER NOT NULL DEFAULT 0"),
        ("last_status_change", "TIMESTAMP"),
    ),
}


def migrate_controller_columns(connection: sqlite3.Connection) -> None:
    """Add new controller columns idempotently to pre-existing Day 1/2 tables."""
    for table_name, columns in _ADD_COLUMN_MIGRATIONS.items():
        existing = {
            row["name"]
            for row in connection.execute(
                f"PRAGMA table_info({table_name});"
            ).fetchall()
        }
        for col_name, col_def in columns:
            if col_name not in existing:
                connection.execute(
                    f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def};"
                )


def create_tables(connection: sqlite3.Connection) -> None:
    """Execute idempotent table creation statements on an open connection."""
    for statement in SCHEMA_STATEMENTS:
        connection.execute(statement)


def create_indexes(connection: sqlite3.Connection) -> None:
    """Create idempotent indexes required for device UID and management IP uniqueness."""
    for statement in INDEX_STATEMENTS:
        connection.execute(statement)


def remove_ipam_schema(connection: sqlite3.Connection) -> bool:
    """Safely remove legacy IPAM table/indexes/events while preserving all device data.

    Returns True if legacy IPAM artifacts were removed, False if already clean.
    """
    existing_table = connection.execute(
        """
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table' AND name = 'ip_allocations';
        """
    ).fetchone()
    existing_ipam_events = connection.execute(
        """
        SELECT 1
        FROM event_logs
        WHERE event_type IN ('IP_ALLOCATED', 'IP_RELEASED')
        LIMIT 1;
        """
    ).fetchone()

    changed = existing_table is not None or existing_ipam_events is not None
    if not changed:
        return False

    connection.execute("DROP INDEX IF EXISTS uq_ip_allocations_active_device;")
    connection.execute("DROP INDEX IF EXISTS uq_ip_allocations_active_ip;")
    connection.execute("DROP TABLE IF EXISTS ip_allocations;")
    connection.execute(
        "DELETE FROM event_logs WHERE event_type IN ('IP_ALLOCATED', 'IP_RELEASED');"
    )

    fk_violations = connection.execute("PRAGMA foreign_key_check;").fetchall()
    if fk_violations:
        raise sqlite3.IntegrityError(
            "Foreign key check failed during IPAM schema cleanup: "
            f"{len(fk_violations)} violation(s) found."
        )

    return True
