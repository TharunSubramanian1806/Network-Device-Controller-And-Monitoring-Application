"""CRUD operations for the devices table."""

import sqlite3

_UNSET = object()


def create_device(
    connection: sqlite3.Connection,
    device_name: str,
    container_id: str | None = None,
) -> int:
    """Insert a new device record and return its generated device_id."""
    cursor = connection.execute(
        """
        INSERT INTO devices (device_name, container_id)
        VALUES (?, ?);
        """,
        (device_name, container_id),
    )
    return int(cursor.lastrowid)


def get_device_by_id(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve a device record by its device_id."""
    cursor = connection.execute(
        """
        SELECT device_id, device_name, container_id, created_at
        FROM devices
        WHERE device_id = ?;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def get_device_by_name(
    connection: sqlite3.Connection,
    device_name: str,
) -> sqlite3.Row | None:
    """Retrieve a device record by its unique device_name."""
    cursor = connection.execute(
        """
        SELECT device_id, device_name, container_id, created_at
        FROM devices
        WHERE device_name = ?;
        """,
        (device_name,),
    )
    return cursor.fetchone()


def list_devices(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve all registered devices ordered by device_id."""
    cursor = connection.execute(
        """
        SELECT device_id, device_name, container_id, created_at
        FROM devices
        ORDER BY device_id ASC;
        """
    )
    return cursor.fetchall()


def update_device(
    connection: sqlite3.Connection,
    device_id: int,
    device_name: str | None = None,
    container_id: str | None | object = _UNSET,
) -> bool:
    """Update device_name and/or container_id for an existing device."""
    assignments: list[str] = []
    params: list[object] = []

    if device_name is not None:
        assignments.append("device_name = ?")
        params.append(device_name)

    if container_id is not _UNSET:
        assignments.append("container_id = ?")
        params.append(container_id)

    if not assignments:
        return False

    params.append(device_id)
    query = f"UPDATE devices SET {', '.join(assignments)} WHERE device_id = ?;"
    cursor = connection.execute(query, params)
    return cursor.rowcount > 0


def delete_device(connection: sqlite3.Connection, device_id: int) -> bool:
    """Delete a device record by device_id and return whether a row was removed."""
    cursor = connection.execute(
        "DELETE FROM devices WHERE device_id = ?;",
        (device_id,),
    )
    return cursor.rowcount > 0
