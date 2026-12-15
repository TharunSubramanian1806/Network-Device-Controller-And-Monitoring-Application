"""Database operations for the device_status table."""

import sqlite3

VALID_DEVICE_STATUSES = ("ONLINE", "OFFLINE", "UNKNOWN")
_UNSET = object()


def insert_device_status(
    connection: sqlite3.Connection,
    device_id: int,
    status: str = "UNKNOWN",
    last_heartbeat: str | None = None,
) -> None:
    """Insert an initial status record for a registered device."""
    connection.execute(
        """
        INSERT INTO device_status (device_id, status, last_heartbeat)
        VALUES (?, ?, ?);
        """,
        (device_id, status, last_heartbeat),
    )


def get_device_status(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the current status record for a device."""
    cursor = connection.execute(
        """
        SELECT device_id, status, last_heartbeat
        FROM device_status
        WHERE device_id = ?;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def update_device_status(
    connection: sqlite3.Connection,
    device_id: int,
    status: str,
    last_heartbeat: str | None | object = _UNSET,
) -> bool:
    """Update a device's status and optionally its last_heartbeat timestamp."""
    if last_heartbeat is _UNSET:
        cursor = connection.execute(
            """
            UPDATE device_status
            SET status = ?
            WHERE device_id = ?;
            """,
            (status, device_id),
        )
    else:
        cursor = connection.execute(
            """
            UPDATE device_status
            SET status = ?, last_heartbeat = ?
            WHERE device_id = ?;
            """,
            (status, last_heartbeat, device_id),
        )
    return cursor.rowcount > 0


def upsert_device_status(
    connection: sqlite3.Connection,
    device_id: int,
    status: str,
    last_heartbeat: str | None = None,
) -> None:
    """Insert or update a device's status record."""
    connection.execute(
        """
        INSERT INTO device_status (device_id, status, last_heartbeat)
        VALUES (?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            status = excluded.status,
            last_heartbeat = excluded.last_heartbeat;
        """,
        (device_id, status, last_heartbeat),
    )


def list_device_statuses(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve status records for all devices ordered by device_id."""
    cursor = connection.execute(
        """
        SELECT device_id, status, last_heartbeat
        FROM device_status
        ORDER BY device_id ASC;
        """
    )
    return cursor.fetchall()


def delete_device_status(
    connection: sqlite3.Connection,
    device_id: int,
) -> bool:
    """Delete the status record for a device."""
    cursor = connection.execute(
        "DELETE FROM device_status WHERE device_id = ?;",
        (device_id,),
    )
    return cursor.rowcount > 0
