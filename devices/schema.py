"""Local SQLite schema definitions for a simulated AP device."""

import sqlite3

CREATE_DEVICE_IDENTITY_TABLE = """
CREATE TABLE IF NOT EXISTS device_identity (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    device_uid TEXT NOT NULL,
    device_name TEXT NOT NULL,
    mac_address TEXT,
    device_type TEXT NOT NULL,
    management_ip TEXT NOT NULL,
    location TEXT,
    initialized_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

CREATE_APPLIED_CONFIGURATION_TABLE = """
CREATE TABLE IF NOT EXISTS applied_configuration (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    device_name TEXT NOT NULL,
    mac_address TEXT,
    ssid TEXT,
    vlan_id INTEGER,
    location TEXT,
    device_type TEXT,
    config_version INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


def create_device_tables(connection: sqlite3.Connection) -> None:
    """Create the simulated device's local identity and configuration tables."""
    connection.execute(CREATE_DEVICE_IDENTITY_TABLE)
    connection.execute(CREATE_APPLIED_CONFIGURATION_TABLE)
