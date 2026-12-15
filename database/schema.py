"""SQLite database schema definitions for the Wireless Controller."""

import sqlite3

TABLE_NAMES = (
    "devices",
    "ip_allocations",
    "device_configurations",
    "device_status",
    "event_logs",
)

CREATE_DEVICES_TABLE = """
CREATE TABLE IF NOT EXISTS devices (
    device_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_name TEXT NOT NULL UNIQUE,
    container_id TEXT UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

CREATE_IP_ALLOCATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS ip_allocations (
    allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL UNIQUE,
    ip_address TEXT NOT NULL UNIQUE,
    allocation_status TEXT NOT NULL CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
    allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
);
"""

CREATE_DEVICE_CONFIGURATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS device_configurations (
    config_id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL UNIQUE,
    ssid TEXT,
    channel INTEGER,
    tx_power_dbm REAL,
    channel_width_mhz INTEGER,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
);
"""

CREATE_DEVICE_STATUS_TABLE = """
CREATE TABLE IF NOT EXISTS device_status (
    device_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('ONLINE', 'OFFLINE', 'UNKNOWN')),
    last_heartbeat TIMESTAMP,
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
    CREATE_IP_ALLOCATIONS_TABLE,
    CREATE_DEVICE_CONFIGURATIONS_TABLE,
    CREATE_DEVICE_STATUS_TABLE,
    CREATE_EVENT_LOGS_TABLE,
)


def create_tables(connection: sqlite3.Connection) -> None:
    """Execute idempotent table creation statements on an open connection."""
    for statement in SCHEMA_STATEMENTS:
        connection.execute(statement)
