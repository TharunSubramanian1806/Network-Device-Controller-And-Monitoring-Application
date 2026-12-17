"""Database operations for the device_configurations table."""

import sqlite3

VALID_SYNC_STATUSES = ("SYNCED", "OUT_OF_SYNC", "DEVICE_UNREACHABLE")
_UNSET = object()

_CONFIG_COLUMNS = (
    "config_id, device_id, ssid, channel, tx_power_dbm, channel_width_mhz, "
    "mac_address, vlan_id, location, device_type, desired_version, "
    "applied_version, sync_status, last_sync_error, last_synced_at, updated_at"
)


def create_configuration(
    connection: sqlite3.Connection,
    device_id: int,
    ssid: str | None = None,
    channel: int | None = None,
    tx_power_dbm: float | None = None,
    channel_width_mhz: int | None = None,
    mac_address: str | None = None,
    vlan_id: int | None = None,
    location: str | None = None,
    device_type: str | None = None,
    desired_version: int = 0,
    applied_version: int = 0,
    sync_status: str = "OUT_OF_SYNC",
) -> int:
    """Insert a configuration record for a device and return its config_id."""
    cursor = connection.execute(
        """
        INSERT INTO device_configurations (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz,
            mac_address,
            vlan_id,
            location,
            device_type,
            desired_version,
            applied_version,
            sync_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz,
            mac_address,
            vlan_id,
            location,
            device_type,
            desired_version,
            applied_version,
            sync_status,
        ),
    )
    return int(cursor.lastrowid)


def get_configuration_by_device(
    connection: sqlite3.Connection,
    device_id: int,
) -> sqlite3.Row | None:
    """Retrieve the current configuration and sync status for a device."""
    cursor = connection.execute(
        f"""
        SELECT {_CONFIG_COLUMNS}
        FROM device_configurations
        WHERE device_id = ?;
        """,
        (device_id,),
    )
    return cursor.fetchone()


def list_configurations(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Retrieve stored configurations for all devices."""
    cursor = connection.execute(
        f"""
        SELECT {_CONFIG_COLUMNS}
        FROM device_configurations
        ORDER BY device_id ASC;
        """
    )
    return cursor.fetchall()


def update_configuration(
    connection: sqlite3.Connection,
    device_id: int,
    ssid: str | None | object = _UNSET,
    channel: int | None | object = _UNSET,
    tx_power_dbm: float | None | object = _UNSET,
    channel_width_mhz: int | None | object = _UNSET,
    mac_address: str | None | object = _UNSET,
    vlan_id: int | None | object = _UNSET,
    location: str | None | object = _UNSET,
    device_type: str | None | object = _UNSET,
) -> bool:
    """Update provided configuration fields for a device."""
    field_updates = (
        ("ssid", ssid),
        ("channel", channel),
        ("tx_power_dbm", tx_power_dbm),
        ("channel_width_mhz", channel_width_mhz),
        ("mac_address", mac_address),
        ("vlan_id", vlan_id),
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
    mac_address: str | None = None,
    vlan_id: int | None = None,
    location: str | None = None,
    device_type: str | None = None,
    desired_version: int = 0,
    applied_version: int | None = None,
    sync_status: str = "OUT_OF_SYNC",
    last_sync_error: str | None = None,
    last_synced_at: str | None = None,
) -> sqlite3.Row | None:
    """Insert or update a device's desired configuration while keeping one row per device."""
    resolved_applied = applied_version if applied_version is not None else 0
    connection.execute(
        """
        INSERT INTO device_configurations (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz,
            mac_address,
            vlan_id,
            location,
            device_type,
            desired_version,
            applied_version,
            sync_status,
            last_sync_error,
            last_synced_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(device_id) DO UPDATE SET
            ssid = excluded.ssid,
            channel = excluded.channel,
            tx_power_dbm = excluded.tx_power_dbm,
            channel_width_mhz = excluded.channel_width_mhz,
            mac_address = excluded.mac_address,
            vlan_id = excluded.vlan_id,
            location = excluded.location,
            device_type = excluded.device_type,
            desired_version = excluded.desired_version,
            applied_version = CASE
                WHEN ? IS NOT NULL THEN excluded.applied_version
                ELSE device_configurations.applied_version
            END,
            sync_status = excluded.sync_status,
            last_sync_error = excluded.last_sync_error,
            last_synced_at = COALESCE(
                excluded.last_synced_at,
                device_configurations.last_synced_at
            ),
            updated_at = CURRENT_TIMESTAMP;
        """,
        (
            device_id,
            ssid,
            channel,
            tx_power_dbm,
            channel_width_mhz,
            mac_address,
            vlan_id,
            location,
            device_type,
            desired_version,
            resolved_applied,
            sync_status,
            last_sync_error,
            last_synced_at,
            applied_version,
        ),
    )
    return get_configuration_by_device(connection, device_id)


def update_sync_state(
    connection: sqlite3.Connection,
    device_id: int,
    sync_status: str,
    applied_version: int | object = _UNSET,
    last_sync_error: str | None | object = _UNSET,
    last_synced_at: str | None | object = _UNSET,
) -> bool:
    """Update persistent configuration synchronization state for a device."""
    assignments = ["sync_status = ?"]
    params: list[object] = [sync_status]

    if applied_version is not _UNSET:
        assignments.append("applied_version = ?")
        params.append(applied_version)
    if last_sync_error is not _UNSET:
        assignments.append("last_sync_error = ?")
        params.append(last_sync_error)
    if last_synced_at is not _UNSET:
        assignments.append("last_synced_at = ?")
        params.append(last_synced_at)

    params.append(device_id)
    query = (
        f"UPDATE device_configurations "
        f"SET {', '.join(assignments)} "
        f"WHERE device_id = ?;"
    )
    cursor = connection.execute(query, params)
    return cursor.rowcount > 0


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
