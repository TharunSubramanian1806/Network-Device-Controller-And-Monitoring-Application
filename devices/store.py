"""Local SQLite persistence store for a simulated AP device."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

from devices.db import (
    close_device_connection,
    get_device_connection,
    resolve_device_db_path,
)
from devices.schema import create_device_tables

_MAC_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


class DeviceConfigValidationError(ValueError):
    """Raised when a device rejects an invalid configuration payload."""


@dataclass(frozen=True, slots=True)
class DeviceIdentity:
    """Simulated device identity persisted in its local SQLite database."""

    device_uid: str
    device_name: str
    mac_address: str | None
    device_type: str
    management_ip: str
    location: str | None
    initialized_at: str | None


@dataclass(frozen=True, slots=True)
class AppliedConfiguration:
    """Applied device configuration and version persisted in device SQLite."""

    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None
    config_version: int
    updated_at: str | None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_device_config_fields(
    device_name: str,
    mac_address: str | None,
    ssid: str | None,
    vlan_id: int | None,
    location: str | None,
    device_type: str | None,
) -> tuple[str, str | None, str | None, int | None, str | None, str | None]:
    """Validate and normalize configuration fields received by the device."""
    if not isinstance(device_name, str) or not device_name.strip():
        raise DeviceConfigValidationError("device_name must be a non-empty string.")
    clean_name = device_name.strip()
    if len(clean_name) > 64:
        raise DeviceConfigValidationError("device_name must be <= 64 characters.")

    clean_mac: str | None = None
    if mac_address is not None and str(mac_address).strip():
        raw_mac = str(mac_address).strip()
        if not _MAC_PATTERN.match(raw_mac):
            raise DeviceConfigValidationError(
                "mac_address must be a valid MAC address (e.g., AA:BB:CC:DD:EE:FF)."
            )
        clean_mac = raw_mac.replace("-", ":").upper()

    clean_ssid: str | None = None
    if ssid is not None and str(ssid).strip():
        raw_ssid = str(ssid).strip()
        if len(raw_ssid) > 32:
            raise DeviceConfigValidationError("ssid must be <= 32 characters.")
        clean_ssid = raw_ssid

    clean_vlan: int | None = None
    if vlan_id is not None and vlan_id != 0:
        if isinstance(vlan_id, bool) or not isinstance(vlan_id, int):
            raise DeviceConfigValidationError("vlan_id must be an integer.")
        if not (1 <= vlan_id <= 4094):
            raise DeviceConfigValidationError("vlan_id must be between 1 and 4094.")
        clean_vlan = vlan_id

    clean_location = location.strip() if isinstance(location, str) and location.strip() else None
    clean_type = (
        device_type.strip()
        if isinstance(device_type, str) and device_type.strip()
        else None
    )
    return clean_name, clean_mac, clean_ssid, clean_vlan, clean_location, clean_type


class DeviceStore:
    """Thread-safe local SQLite repository owned exclusively by one device."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = resolve_device_db_path(db_path)

    def initialize(
        self,
        device_uid: str,
        device_name: str,
        management_ip: str,
        device_type: str = "WLAN-AP",
        mac_address: str | None = None,
        location: str | None = None,
    ) -> DeviceIdentity:
        """Create local DB tables and seed identity/config if not already present."""
        if not device_uid or not device_uid.strip():
            raise ValueError("DEVICE_ID (device_uid) must be non-empty.")

        connection: sqlite3.Connection | None = None
        try:
            connection = get_device_connection(self._db_path, isolation_level=None)
            connection.execute("BEGIN IMMEDIATE;")
            create_device_tables(connection)

            existing_id = connection.execute(
                "SELECT * FROM device_identity WHERE id = 1;"
            ).fetchone()
            if existing_id is None:
                now = _utc_now_iso()
                clean_mac = (
                    mac_address.strip().replace("-", ":").upper()
                    if mac_address and mac_address.strip()
                    else None
                )
                connection.execute(
                    """
                    INSERT INTO device_identity (
                        id, device_uid, device_name, mac_address,
                        device_type, management_ip, location, initialized_at
                    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        device_uid.strip(),
                        device_name.strip(),
                        clean_mac,
                        device_type.strip(),
                        management_ip.strip(),
                        location.strip() if location and location.strip() else None,
                        now,
                    ),
                )
            else:
                # Always reflect container start DEVICE_ID & management IP if restarted.
                connection.execute(
                    """
                    UPDATE device_identity
                    SET device_uid = ?, management_ip = ?
                    WHERE id = 1;
                    """,
                    (device_uid.strip(), management_ip.strip()),
                )

            existing_cfg = connection.execute(
                "SELECT * FROM applied_configuration WHERE id = 1;"
            ).fetchone()
            if existing_cfg is None:
                identity_row = connection.execute(
                    "SELECT * FROM device_identity WHERE id = 1;"
                ).fetchone()
                connection.execute(
                    """
                    INSERT INTO applied_configuration (
                        id, device_name, mac_address, ssid, vlan_id,
                        location, device_type, config_version, updated_at
                    ) VALUES (1, ?, ?, NULL, NULL, ?, ?, 0, ?);
                    """,
                    (
                        identity_row["device_name"],
                        identity_row["mac_address"],
                        identity_row["location"],
                        identity_row["device_type"],
                        _utc_now_iso(),
                    ),
                )

            connection.execute("COMMIT;")
            return self.get_identity()
        except sqlite3.Error:
            if connection is not None and connection.in_transaction:
                connection.execute("ROLLBACK;")
            raise
        finally:
            close_device_connection(connection)

    def get_identity(self) -> DeviceIdentity:
        """Read the device's persisted identity from local SQLite."""
        connection = get_device_connection(self._db_path)
        try:
            row = connection.execute(
                "SELECT * FROM device_identity WHERE id = 1;"
            ).fetchone()
            if row is None:
                raise RuntimeError("Device identity has not been initialized.")
            return DeviceIdentity(
                device_uid=str(row["device_uid"]),
                device_name=str(row["device_name"]),
                mac_address=row["mac_address"],
                device_type=str(row["device_type"]),
                management_ip=str(row["management_ip"]),
                location=row["location"],
                initialized_at=row["initialized_at"],
            )
        finally:
            close_device_connection(connection)

    def get_configuration(self) -> AppliedConfiguration:
        """Read the currently applied configuration and version from local SQLite."""
        connection = get_device_connection(self._db_path)
        try:
            row = connection.execute(
                "SELECT * FROM applied_configuration WHERE id = 1;"
            ).fetchone()
            if row is None:
                raise RuntimeError("Device configuration table has not been initialized.")
            return AppliedConfiguration(
                device_name=str(row["device_name"]),
                mac_address=row["mac_address"],
                ssid=row["ssid"],
                vlan_id=int(row["vlan_id"]) if row["vlan_id"] is not None else None,
                location=row["location"],
                device_type=row["device_type"],
                config_version=int(row["config_version"]),
                updated_at=row["updated_at"],
            )
        finally:
            close_device_connection(connection)

    def apply_configuration(
        self,
        device_name: str,
        mac_address: str | None = None,
        ssid: str | None = None,
        vlan_id: int | None = None,
        location: str | None = None,
        device_type: str | None = None,
        desired_version: int | None = None,
    ) -> AppliedConfiguration:
        """Validate and persist a new configuration atomically before returning."""
        clean_name, clean_mac, clean_ssid, clean_vlan, clean_loc, clean_type = (
            validate_device_config_fields(
                device_name=device_name,
                mac_address=mac_address,
                ssid=ssid,
                vlan_id=vlan_id,
                location=location,
                device_type=device_type,
            )
        )

        if desired_version is not None and desired_version < 1:
            raise DeviceConfigValidationError("desired_version must be >= 1.")

        now = _utc_now_iso()
        connection: sqlite3.Connection | None = None
        try:
            connection = get_device_connection(self._db_path, isolation_level=None)
            connection.execute("BEGIN IMMEDIATE;")
            current = connection.execute(
                "SELECT config_version FROM applied_configuration WHERE id = 1;"
            ).fetchone()
            current_version = int(current["config_version"]) if current is not None else 0
            next_version = (
                desired_version if desired_version is not None else current_version + 1
            )

            connection.execute(
                """
                UPDATE applied_configuration
                SET device_name = ?,
                    mac_address = ?,
                    ssid = ?,
                    vlan_id = ?,
                    location = ?,
                    device_type = ?,
                    config_version = ?,
                    updated_at = ?
                WHERE id = 1;
                """,
                (
                    clean_name,
                    clean_mac,
                    clean_ssid,
                    clean_vlan,
                    clean_loc,
                    clean_type,
                    next_version,
                    now,
                ),
            )
            connection.execute(
                """
                UPDATE device_identity
                SET device_name = ?,
                    mac_address = COALESCE(?, mac_address),
                    location = ?,
                    device_type = COALESCE(?, device_type)
                WHERE id = 1;
                """,
                (clean_name, clean_mac, clean_loc, clean_type),
            )
            connection.execute("COMMIT;")
        except sqlite3.Error:
            if connection is not None and connection.in_transaction:
                connection.execute("ROLLBACK;")
            raise
        finally:
            close_device_connection(connection)

        return self.get_configuration()
