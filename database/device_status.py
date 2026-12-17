"""Database operations for the device_status table."""

import sqlite3

VALID_DEVICE_STATUSES = ("ONLINE", "OFFLINE", "UNKNOWN")
_UNSET = object()

_STATUS_COLUMNS = (
    "device_id, status, last_heartbeat, consecutive_failures, last_status_change"
)


def insert_device_status(
    connection: sqlite3.Connection,
    device_id: int,
    status: str = "UNKNOWN",
    last_heartbeat: str | None = None,
    consecutive_failures: int = 0,
    last_status_change: str | None = None,
) -> None:
    """Insert an initial status record for a registered device."""
    connection.execute(
        """
        INSERT INTO device_status (
            device_id,
            status,
            last_heartbeat,
            consecutive_failures,
            last_status_change
        )
        VALUES (?, ?, ?, ?, ?);
        """,
        (device_id, status, last_heartbeat, consecutive_failures, last_status_change),
    )


def get_device_status(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the current status record for a device."""
    cursor = connection.execute(
        f"""
        SELECT {_STATUS_COLUMNS}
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
    consecutive_failures: int | object = _UNSET,
    last_status_change: str | None | object = _UNSET,
) -> bool:
    """Update a device's status and optional heartbeat/failure fields."""
    assignments = ["status = ?"]
    params: list[object] = [status]

    if last_heartbeat is not _UNSET:
        assignments.append("last_heartbeat = ?")
        params.append(last_heartbeat)
    if consecutive_failures is not _UNSET:
        assignments.append("consecutive_failures = ?")
        params.append(consecutive_failures)
    if last_status_change is not _UNSET:
        assignments.append("last_status_change = ?")
        params.append(last_status_change)

    params.append(device_id)
    query = f"UPDATE device_status SET {', '.join(assignments)} WHERE device_id = ?;"
    cursor = connection.execute(query, params)
    return cursor.rowcount > 0


def upsert_device_status(
    connection: sqlite3.Connection,
    device_id: int,
    status: str,
    last_heartbeat: str | None = None,
    consecutive_failures: int = 0,
    last_status_change: str | None = None,
) -> None:
    """Insert or update a device's status record."""
    connection.execute(
        """
        INSERT INTO device_status (
            device_id,
            status,
            last_heartbeat,
            consecutive_failures,
            last_status_change
        )
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            status = excluded.status,
            last_heartbeat = COALESCE(
                excluded.last_heartbeat,
                device_status.last_heartbeat
            ),
            consecutive_failures = excluded.consecutive_failures,
            last_status_change = COALESCE(
                excluded.last_status_change,
                device_status.last_status_change
            );
        """,
        (device_id, status, last_heartbeat, consecutive_failures, last_status_change),
    )


def list_device_statuses(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve status records for all devices ordered by device_id."""
    cursor = connection.execute(
        f"""
        SELECT {_STATUS_COLUMNS}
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
