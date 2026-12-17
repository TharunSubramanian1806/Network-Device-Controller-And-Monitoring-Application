"""CRUD operations for the devices table."""

import sqlite3

_UNSET = object()
UNSET = _UNSET

_DEVICE_COLUMNS = (
    "device_id, device_name, container_id, device_uid, management_ip, "
    "grpc_port, mac_address, location, device_type, created_at"
)


def create_device(
    connection: sqlite3.Connection,
    device_name: str,
    container_id: str | None = None,
    device_uid: str | None = None,
    management_ip: str | None = None,
    grpc_port: int = 50051,
    mac_address: str | None = None,
    location: str | None = None,
    device_type: str | None = None,
) -> int:
    """Insert a new device record and return its generated device_id."""
    cursor = connection.execute(
        """
        INSERT INTO devices (
            device_name,
            container_id,
            device_uid,
            management_ip,
            grpc_port,
            mac_address,
            location,
            device_type
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            device_name,
            container_id,
            device_uid,
            management_ip,
            grpc_port,
            mac_address,
            location,
            device_type,
        ),
    )
    return int(cursor.lastrowid)


def get_device_by_id(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve a device record by its device_id."""
    cursor = connection.execute(
        f"""
        SELECT {_DEVICE_COLUMNS}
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
        f"""
        SELECT {_DEVICE_COLUMNS}
        FROM devices
        WHERE device_name = ?;
        """,
        (device_name,),
    )
    return cursor.fetchone()


def get_device_by_uid(
    connection: sqlite3.Connection,
    device_uid: str,
) -> sqlite3.Row | None:
    """Retrieve a device record by its unique DEVICE_ID (device_uid)."""
    cursor = connection.execute(
        f"""
        SELECT {_DEVICE_COLUMNS}
        FROM devices
        WHERE device_uid = ?;
        """,
        (device_uid,),
    )
    return cursor.fetchone()


def get_device_by_management_ip(
    connection: sqlite3.Connection,
    management_ip: str,
) -> sqlite3.Row | None:
    """Retrieve a device record by its immutable management_ip."""
    cursor = connection.execute(
        f"""
        SELECT {_DEVICE_COLUMNS}
        FROM devices
        WHERE management_ip = ?;
        """,
        (management_ip,),
    )
    return cursor.fetchone()


def list_devices(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve all registered devices ordered by device_id."""
    cursor = connection.execute(
        f"""
        SELECT {_DEVICE_COLUMNS}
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
    mac_address: str | None | object = _UNSET,
    location: str | None | object = _UNSET,
    device_type: str | None | object = _UNSET,
) -> bool:
    """Update editable metadata fields for an existing device."""
    field_updates: tuple[tuple[str, object], ...] = (
        ("device_name", device_name if device_name is not None else _UNSET),
        ("container_id", container_id),
        ("mac_address", mac_address),
        ("location", location),
        ("device_type", device_type),
    )

    assignments: list[str] = []
    params: list[object] = []

    for column, value in field_updates:
        if value is not _UNSET:
            assignments.append(f"{column} = ?")
            params.append(value)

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
