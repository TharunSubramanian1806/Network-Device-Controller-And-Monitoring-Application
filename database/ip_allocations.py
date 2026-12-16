"""Database operations for the ip_allocations table."""

import sqlite3

VALID_ALLOCATION_STATUSES = ("ALLOCATED", "RELEASED")

_ALLOCATION_COLUMNS = (
    "allocation_id, device_id, ip_address, allocation_status, "
    "allocated_at, released_at"
)


def create_ip_allocation(
    connection: sqlite3.Connection,
    device_id: int,
    ip_address: str,
    allocation_status: str = "ALLOCATED",
) -> int:
    """Insert an IP allocation record and return its allocation_id."""
    cursor = connection.execute(
        """
        INSERT INTO ip_allocations (device_id, ip_address, allocation_status)
        VALUES (?, ?, ?);
        """,
        (device_id, ip_address, allocation_status),
    )
    return int(cursor.lastrowid)


def get_ip_allocation_by_id(
    connection: sqlite3.Connection,
    allocation_id: int,
) -> sqlite3.Row | None:
    """Retrieve an IP allocation record by allocation_id."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE allocation_id = ?;
        """,
        (allocation_id,),
    )
    return cursor.fetchone()


def get_ip_allocation_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the most recent IP allocation record for a device."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE device_id = ?
        ORDER BY allocation_id DESC
        LIMIT 1;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def get_ip_allocation_by_ip(
    connection: sqlite3.Connection,
    ip_address: str,
) -> sqlite3.Row | None:
    """Retrieve the most recent IP allocation record for an IP address."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE ip_address = ?
        ORDER BY allocation_id DESC
        LIMIT 1;
        """,
        (ip_address,),
    )
    return cursor.fetchone()


def get_active_allocation_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the currently active (ALLOCATED) record for a device, if any."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE device_id = ? AND allocation_status = 'ALLOCATED';
        """,
        (device_id,),
    )
    return cursor.fetchone()


def get_active_allocation_by_ip(
    connection: sqlite3.Connection,
    ip_address: str,
) -> sqlite3.Row | None:
    """Retrieve the currently active (ALLOCATED) record for an IP, if any."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE ip_address = ? AND allocation_status = 'ALLOCATED';
        """,
        (ip_address,),
    )
    return cursor.fetchone()


def list_ip_allocations(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve all IP allocation records ordered by allocation_id."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        ORDER BY allocation_id ASC;
        """
    )
    return cursor.fetchall()


def list_active_ip_allocations(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve all currently active (ALLOCATED) IP allocation records."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE allocation_status = 'ALLOCATED'
        ORDER BY allocation_id ASC;
        """
    )
    return cursor.fetchall()


def get_active_ip_addresses(connection: sqlite3.Connection) -> list[str]:
    """Retrieve all currently active (ALLOCATED) IPv4 address strings."""
    cursor = connection.execute(
        """
        SELECT ip_address
        FROM ip_allocations
        WHERE allocation_status = 'ALLOCATED'
        ORDER BY allocation_id ASC;
        """
    )
    return [row["ip_address"] for row in cursor.fetchall()]


def get_allocation_history_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> list[sqlite3.Row]:
    """Retrieve full allocation history for a device ordered oldest to newest."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE device_id = ?
        ORDER BY allocation_id ASC;
        """,
        (device_id,),
    )
    return cursor.fetchall()


def get_allocation_history_by_ip(
    connection: sqlite3.Connection,
    ip_address: str,
) -> list[sqlite3.Row]:
    """Retrieve full allocation history for an IP address ordered oldest to newest."""
    cursor = connection.execute(
        f"""
        SELECT {_ALLOCATION_COLUMNS}
        FROM ip_allocations
        WHERE ip_address = ?
        ORDER BY allocation_id ASC;
        """,
        (ip_address,),
    )
    return cursor.fetchall()


def release_allocation_by_id(
    connection: sqlite3.Connection,
    allocation_id: int,
) -> bool:
    """Mark an active allocation as RELEASED and record its release timestamp."""
    cursor = connection.execute(
        """
        UPDATE ip_allocations
        SET allocation_status = 'RELEASED',
            released_at = CURRENT_TIMESTAMP
        WHERE allocation_id = ? AND allocation_status = 'ALLOCATED';
        """,
        (allocation_id,),
    )
    return cursor.rowcount > 0


def update_ip_allocation_status(
    connection: sqlite3.Connection,
    device_id: int,
    allocation_status: str,
) -> bool:
    """Update allocation_status for a device's latest allocation record."""
    if allocation_status == "RELEASED":
        cursor = connection.execute(
            """
            UPDATE ip_allocations
            SET allocation_status = ?,
                released_at = CURRENT_TIMESTAMP
            WHERE allocation_id = (
                SELECT allocation_id
                FROM ip_allocations
                WHERE device_id = ?
                ORDER BY allocation_id DESC
                LIMIT 1
            );
            """,
            (allocation_status, device_id),
        )
    else:
        cursor = connection.execute(
            """
            UPDATE ip_allocations
            SET allocation_status = ?,
                released_at = NULL
            WHERE allocation_id = (
                SELECT allocation_id
                FROM ip_allocations
                WHERE device_id = ?
                ORDER BY allocation_id DESC
                LIMIT 1
            );
            """,
            (allocation_status, device_id),
        )
    return cursor.rowcount > 0


def delete_ip_allocation(
    connection: sqlite3.Connection,
    device_id: int,
) -> bool:
    """Delete IP allocation records for a given device_id."""
    cursor = connection.execute(
        "DELETE FROM ip_allocations WHERE device_id = ?;",
        (device_id,),
    )
    return cursor.rowcount > 0
