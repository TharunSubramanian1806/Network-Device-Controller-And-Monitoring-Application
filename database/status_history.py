"""Database operations for the device_status_history table."""

import sqlite3

_HISTORY_COLUMNS = (
    "history_id, device_id, previous_status, new_status, reason, recorded_at"
)


def create_status_history(
    connection: sqlite3.Connection,
    device_id: int,
    previous_status: str | None,
    new_status: str,
    reason: str | None = None,
    recorded_at: str | None = None,
) -> int:
    """Insert a device status transition history entry and return history_id."""
    if recorded_at is None:
        cursor = connection.execute(
            """
            INSERT INTO device_status_history (
                device_id,
                previous_status,
                new_status,
                reason
            )
            VALUES (?, ?, ?, ?);
            """,
            (device_id, previous_status, new_status, reason),
        )
    else:
        cursor = connection.execute(
            """
            INSERT INTO device_status_history (
                device_id,
                previous_status,
                new_status,
                reason,
                recorded_at
            )
            VALUES (?, ?, ?, ?, ?);
            """,
            (device_id, previous_status, new_status, reason, recorded_at),
        )
    return int(cursor.lastrowid)


def get_status_history_by_device(
    connection: sqlite3.Connection,
    device_id: int,
    limit: int = 100,
    offset: int = 0,
) -> list[sqlite3.Row]:
    """Retrieve status transition history for a device newest-first."""
    cursor = connection.execute(
        f"""
        SELECT {_HISTORY_COLUMNS}
        FROM device_status_history
        WHERE device_id = ?
        ORDER BY history_id DESC
        LIMIT ? OFFSET ?;
        """,
        (device_id, limit, offset),
    )
    return cursor.fetchall()


def count_status_history_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> int:
    """Count total status transition entries for a device."""
    row = connection.execute(
        "SELECT COUNT(*) AS total FROM device_status_history WHERE device_id = ?;",
        (device_id,),
    ).fetchone()
    return int(row["total"]) if row is not None else 0
