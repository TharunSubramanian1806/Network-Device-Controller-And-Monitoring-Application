"""Database operations for the device_configurations table."""

import sqlite3

_UNSET = object()


def create_configuration(
    connection: sqlite3.Connection,
    device_id: int,
    ssid: str | None = None,
    channel: int | None = None,
    tx_power_dbm: float | None = None,
    channel_width_mhz: int | None = None,
) -> int:
    """Insert a configuration record for a device and return its config_id."""
    cursor = connection.execute(
        """
        INSERT INTO device_configurations (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz
        )
        VALUES (?, ?, ?, ?, ?);
        """,
        (device_id, ssid, channel, tx_power_dbm, channel_width_mhz),
    )
    return int(cursor.lastrowid)


def get_configuration_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the current configuration for a device."""
    cursor = connection.execute(
        """
        SELECT config_id, device_id, ssid, channel, tx_power_dbm,
               channel_width_mhz, updated_at
        FROM device_configurations
        WHERE device_id = ?;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def update_configuration(
    connection: sqlite3.Connection,
    device_id: int,
    ssid: str | None | object = _UNSET,
    channel: int | None | object = _UNSET,
    tx_power_dbm: float | None | object = _UNSET,
    channel_width_mhz: int | None | object = _UNSET,
) -> bool:
    """Update provided configuration fields for a device."""
    field_updates = (
        ("ssid", ssid),
        ("channel", channel),
        ("tx_power_dbm", tx_power_dbm),
        ("channel_width_mhz", channel_width_mhz),
    )

    assignments: list[str] = []
    params: list[object] = []

    for column, value in field_updates:
        if value is not _UNSET:
            assignments.append(f"{column} = ?")
            params.append(value)

    if not assignments:
        return False

    assignments.append("updated_at = CURRENT_TIMESTAMP")
    params.append(device_id)
    query = (
        f"UPDATE device_configurations "
        f"SET {', '.join(assignments)} "
        f"WHERE device_id = ?;"
    )
    cursor = connection.execute(query, params)
    return cursor.rowcount > 0


def upsert_configuration(
    connection: sqlite3.Connection,
    device_id: int,
    ssid: str | None = None,
    channel: int | None = None,
    tx_power_dbm: float | None = None,
    channel_width_mhz: int | None = None,
) -> sqlite3.Row | None:
    """Insert or replace a device's configuration while preserving one row per device."""
    connection.execute(
        """
        INSERT INTO device_configurations (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz
        )
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            ssid = excluded.ssid,
            channel = excluded.channel,
            tx_power_dbm = excluded.tx_power_dbm,
            channel_width_mhz = excluded.channel_width_mhz,
            updated_at = CURRENT_TIMESTAMP;
        """,
        (device_id, ssid, channel, tx_power_dbm, channel_width_mhz),
    )
    return get_configuration_by_device(connection, device_id)


def delete_configuration(
    connection: sqlite3.Connection,
    device_id: int,
) -> bool:
    """Delete the configuration record for a device."""
    cursor = connection.execute(
        "DELETE FROM device_configurations WHERE device_id = ?;",
        (device_id,),
    )
    return cursor.rowcount > 0
