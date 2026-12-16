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
    device_id INTEGER NOT NULL,
    ip_address TEXT NOT NULL,
    allocation_status TEXT NOT NULL CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
    allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    released_at TIMESTAMP,
    FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
);
"""

CREATE_ACTIVE_DEVICE_IP_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_ip_allocations_active_device
    ON ip_allocations (device_id)
    WHERE allocation_status = 'ALLOCATED';
"""

CREATE_ACTIVE_IP_ADDRESS_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_ip_allocations_active_ip
    ON ip_allocations (ip_address)
    WHERE allocation_status = 'ALLOCATED';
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

INDEX_STATEMENTS = (
    CREATE_ACTIVE_DEVICE_IP_INDEX,
    CREATE_ACTIVE_IP_ADDRESS_INDEX,
)


def create_tables(connection: sqlite3.Connection) -> None:
    """Execute idempotent table creation statements on an open connection."""
    for statement in SCHEMA_STATEMENTS:
        connection.execute(statement)


def create_indexes(connection: sqlite3.Connection) -> None:
    """Create idempotent indexes required for active IP allocation constraints."""
    for statement in INDEX_STATEMENTS:
        connection.execute(statement)


def _has_legacy_table_wide_unique_constraint(
    connection: sqlite3.Connection,
) -> bool:
    """Return True if ip_allocations has Day 1 table-wide UNIQUE constraints."""
    legacy_unique_columns = {("device_id",), ("ip_address",)}
    indexes = connection.execute("PRAGMA index_list(ip_allocations);").fetchall()

    for index in indexes:
        if index["origin"] != "u" or index["unique"] != 1 or index["partial"] != 0:
            continue

        escaped_name = str(index["name"]).replace('"', '""')
        indexed_columns = tuple(
            row["name"]
            for row in connection.execute(
                f'PRAGMA index_info("{escaped_name}");'
            ).fetchall()
        )
        if indexed_columns in legacy_unique_columns:
            return True

    return False


def _ip_allocations_needs_migration(connection: sqlite3.Connection) -> bool:
    """Return True if ip_allocations still uses the Day 1 table layout."""
    columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(ip_allocations);").fetchall()
    }
    if "released_at" not in columns:
        return True

    return _has_legacy_table_wide_unique_constraint(connection)


def _verify_ip_allocations_foreign_keys(connection: sqlite3.Connection) -> None:
    """Raise IntegrityError if any foreign key violations exist in ip_allocations."""
    violations = connection.execute(
        "PRAGMA foreign_key_check(ip_allocations);"
    ).fetchall()
    if violations:
        raise sqlite3.IntegrityError(
            "Foreign key check failed during ip_allocations migration: "
            f"{len(violations)} violation(s) found."
        )


def migrate_ip_allocations_table(connection: sqlite3.Connection) -> bool:
    """Safely migrate Day 1 ip_allocations table to support history and reuse.

    Returns True if a table rebuild migration was performed, False if already current.
    """
    if not _ip_allocations_needs_migration(connection):
        return False

    _verify_ip_allocations_foreign_keys(connection)

    existing_columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(ip_allocations);").fetchall()
    }
    released_at_expr = "released_at" if "released_at" in existing_columns else "NULL"

    connection.execute(
        """
        CREATE TABLE ip_allocations_new (
            allocation_id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id INTEGER NOT NULL,
            ip_address TEXT NOT NULL,
            allocation_status TEXT NOT NULL
                CHECK (allocation_status IN ('ALLOCATED', 'RELEASED')),
            allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            released_at TIMESTAMP,
            FOREIGN KEY (device_id) REFERENCES devices (device_id) ON DELETE CASCADE
        );
        """
    )
    connection.execute(
        f"""
        INSERT INTO ip_allocations_new (
            allocation_id,
            device_id,
            ip_address,
            allocation_status,
            allocated_at,
            released_at
        )
        SELECT
            allocation_id,
            device_id,
            ip_address,
            allocation_status,
            allocated_at,
            {released_at_expr}
        FROM ip_allocations;
        """
    )

    source_count = connection.execute(
        "SELECT COUNT(*) FROM ip_allocations;"
    ).fetchone()[0]
    copied_count = connection.execute(
        "SELECT COUNT(*) FROM ip_allocations_new;"
    ).fetchone()[0]
    if source_count != copied_count:
        raise sqlite3.DatabaseError(
            "Row count mismatch during ip_allocations migration: "
            f"expected {source_count}, copied {copied_count}."
        )

    connection.execute("DROP TABLE ip_allocations;")
    connection.execute("ALTER TABLE ip_allocations_new RENAME TO ip_allocations;")
    _verify_ip_allocations_foreign_keys(connection)
    return True
