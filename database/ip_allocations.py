"""Database operations for the ip_allocations table."""

import sqlite3

VALID_ALLOCATION_STATUSES = ("ALLOCATED", "RELEASED")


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
        """
        SELECT allocation_id, device_id, ip_address, allocation_status, allocated_at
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
    """Retrieve the IP allocation record for a device."""
    cursor = connection.execute(
        """
        SELECT allocation_id, device_id, ip_address, allocation_status, allocated_at
        FROM ip_allocations
        WHERE device_id = ?;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def get_ip_allocation_by_ip(
    connection: sqlite3.Connection,
    ip_address: str,
) -> sqlite3.Row | None:
    """Retrieve an IP allocation record by ip_address."""
    cursor = connection.execute(
        """
        SELECT allocation_id, device_id, ip_address, allocation_status, allocated_at
        FROM ip_allocations
        WHERE ip_address = ?;
        """,
        (ip_address,),
    )
    return cursor.fetchone()


def list_ip_allocations(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve all IP allocation records ordered by allocation_id."""
    cursor = connection.execute(
        """
        SELECT allocation_id, device_id, ip_address, allocation_status, allocated_at
        FROM ip_allocations
        ORDER BY allocation_id ASC;
        """
    )
    return cursor.fetchall()


def update_ip_allocation_status(
    connection: sqlite3.Connection,
    device_id: int,
    allocation_status: str,
) -> bool:
    """Update the allocation_status for a device's IP allocation record."""
    cursor = connection.execute(
        """
        UPDATE ip_allocations
        SET allocation_status = ?
        WHERE device_id = ?;
        """,
        (allocation_status, device_id),
    )
    return cursor.rowcount > 0


def delete_ip_allocation(
    connection: sqlite3.Connection,
    device_id: int,
) -> bool:
    """Delete the IP allocation record for a given device_id."""
    cursor = connection.execute(
        "DELETE FROM ip_allocations WHERE device_id = ?;",
        (device_id,),
    )
    return cursor.rowcount > 0
