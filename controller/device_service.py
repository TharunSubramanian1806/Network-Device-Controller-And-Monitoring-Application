"""AP device onboarding, retrieval, update, and deletion service."""

from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import AddressValueError, IPv4Address
from pathlib import Path
import re
import sqlite3

from controller.config import ControllerSettings
from controller.db_session import run_read_tx, run_write_tx
from controller.exceptions import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceValidationError,
    GRPCCommunicationError,
    ImmutableFieldError,
    InvalidDeviceResponseError,
)
from controller.grpc_client import ControllerGrpcClient, RemoteConfigurationResult
from database.configurations import get_configuration_by_device, upsert_configuration
from database.device_status import get_device_status, insert_device_status
from database.devices import (
    UNSET as _DB_UNSET,
    create_device,
    delete_device as db_delete_device,
    get_device_by_id,
    get_device_by_management_ip,
    get_device_by_name,
    get_device_by_uid,
    list_devices as db_list_devices,
    update_device as db_update_device,
)
from database.event_logs import create_event_log
from database.status_history import create_status_history

_DEVICE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_HOSTNAME_PATTERN = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
_MAC_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_UNSET = _DB_UNSET


@dataclass(frozen=True, slots=True)
class DeviceDetails:
    """Combined device registration, management endpoint, health, and sync state."""

    device_id: int
    device_uid: str | None
    device_name: str
    management_ip: str | None
    grpc_port: int
    mac_address: str | None
    location: str | None
    device_type: str | None
    container_id: str | None
    status: str
    consecutive_failures: int
    last_heartbeat: str | None
    sync_status: str
    desired_version: int
    applied_version: int
    created_at: str | None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_management_ip(management_ip: str) -> str:
    """Validate an IPv4 address or Docker service hostname target."""
    if not isinstance(management_ip, str) or not management_ip.strip():
        raise DeviceValidationError("management_ip must be a non-empty IPv4 address.")
    candidate = management_ip.strip()
    try:
        return str(IPv4Address(candidate))
    except AddressValueError:
        if _HOSTNAME_PATTERN.match(candidate):
            return candidate
    raise DeviceValidationError(
        f"Invalid management_ip '{management_ip}'; provide a valid IPv4 address."
    )


def validate_device_name(device_name: str) -> str:
    """Validate and normalize an AP device name."""
    if not isinstance(device_name, str):
        raise DeviceValidationError("device_name must be a string.")
    normalized = device_name.strip()
    if not normalized or not _DEVICE_NAME_PATTERN.match(normalized):
        raise DeviceValidationError(
            "device_name must be 1-64 characters using letters, digits, '.', '_', or '-'."
        )
    return normalized


def validate_optional_mac(mac_address: str | None) -> str | None:
    """Validate and normalize an optional MAC address."""
    if mac_address is None:
        return None
    if not isinstance(mac_address, str):
        raise DeviceValidationError("mac_address must be a string or null.")
    cleaned = mac_address.strip()
    if not cleaned:
        return None
    if not _MAC_PATTERN.match(cleaned):
        raise DeviceValidationError(
            "mac_address must be a valid MAC address (e.g., AA:BB:CC:DD:EE:FF)."
        )
    return cleaned.replace("-", ":").upper()


def _build_device_details(
    conn: sqlite3.Connection,
    device_row: sqlite3.Row,
) -> DeviceDetails:
    """Assemble DeviceDetails from controller SQLite tables."""
    device_id = int(device_row["device_id"])
    status_row = get_device_status(conn, device_id)
    cfg_row = get_configuration_by_device(conn, device_id)
    return DeviceDetails(
        device_id=device_id,
        device_uid=device_row["device_uid"],
        device_name=str(device_row["device_name"]),
        management_ip=device_row["management_ip"],
        grpc_port=int(device_row["grpc_port"]),
        mac_address=device_row["mac_address"],
        location=device_row["location"],
        device_type=device_row["device_type"],
        container_id=device_row["container_id"],
        status=str(status_row["status"]) if status_row is not None else "UNKNOWN",
        consecutive_failures=(
            int(status_row["consecutive_failures"]) if status_row is not None else 0
        ),
        last_heartbeat=status_row["last_heartbeat"] if status_row is not None else None,
        sync_status=(
            str(cfg_row["sync_status"]) if cfg_row is not None else "OUT_OF_SYNC"
        ),
        desired_version=int(cfg_row["desired_version"]) if cfg_row is not None else 0,
        applied_version=int(cfg_row["applied_version"]) if cfg_row is not None else 0,
        created_at=device_row["created_at"],
    )


class DeviceService:
    """Manages AP onboarding over gRPC, metadata CRUD, and registration removal."""

    def __init__(
        self,
        settings: ControllerSettings,
        grpc_client: ControllerGrpcClient,
        db_path: str | Path | None = None,
    ) -> None:
        self._settings = settings
        self._grpc_client = grpc_client
        self._db_path = db_path

    def onboard_device(
        self,
        management_ip: str,
        grpc_port: int | None = None,
    ) -> DeviceDetails:
        """Onboard a simulated device by calling GetDeviceInfo via gRPC."""
        clean_ip = validate_management_ip(management_ip)
        target_port = (
            self._settings.default_device_grpc_port
            if grpc_port is None
            else grpc_port
        )
        if isinstance(target_port, bool) or not isinstance(target_port, int) or not (
            1 <= target_port <= 65535
        ):
            raise DeviceValidationError("grpc_port must be between 1 and 65535.")

        existing_by_ip = run_read_tx(
            self._db_path,
            lambda conn: get_device_by_management_ip(conn, clean_ip),
        )
        if existing_by_ip is not None:
            raise DeviceAlreadyExistsError(
                f"A device with management_ip '{clean_ip}' is already registered."
            )

        info = self._grpc_client.get_device_info(
            management_ip=clean_ip,
            grpc_port=target_port,
            timeout=self._settings.grpc_timeout_seconds,
        )
        if not info.device_uid.strip() or not info.device_name.strip():
            raise InvalidDeviceResponseError(
                "Device returned incomplete GetDeviceInfo response (missing DEVICE_ID or name)."
            )

        clean_uid = info.device_uid.strip()
        clean_name = validate_device_name(info.device_name)
        clean_mac = validate_optional_mac(info.mac_address)

        remote_cfg: RemoteConfigurationResult | None = None
        try:
            remote_cfg = self._grpc_client.get_configuration(
                management_ip=clean_ip,
                grpc_port=target_port,
                timeout=self._settings.grpc_timeout_seconds,
            )
        except GRPCCommunicationError:
            remote_cfg = None

        now = _utc_now_iso()

        def _persist(conn: sqlite3.Connection) -> int:
            if get_device_by_management_ip(conn, clean_ip) is not None:
                raise DeviceAlreadyExistsError(
                    f"A device with management_ip '{clean_ip}' is already registered."
                )
            if get_device_by_uid(conn, clean_uid) is not None:
                raise DeviceAlreadyExistsError(
                    f"A device with DEVICE_ID '{clean_uid}' is already registered."
                )
            if get_device_by_name(conn, clean_name) is not None:
                raise DeviceAlreadyExistsError(
                    f"A device with device_name '{clean_name}' is already registered."
                )

            try:
                device_id = create_device(
                    conn,
                    device_name=clean_name,
                    container_id=clean_uid,
                    device_uid=clean_uid,
                    management_ip=clean_ip,
                    grpc_port=target_port,
                    mac_address=clean_mac,
                    location=info.location,
                    device_type=info.device_type or "WLAN-AP",
                )
            except sqlite3.IntegrityError as exc:
                raise DeviceAlreadyExistsError(
                    "Device onboarding conflicts with an existing registered device."
                ) from exc

            insert_device_status(
                conn,
                device_id=device_id,
                status="ONLINE",
                last_heartbeat=now,
                consecutive_failures=0,
                last_status_change=now,
            )
            create_status_history(
                conn,
                device_id=device_id,
                previous_status=None,
                new_status="ONLINE",
                reason="Onboarded via gRPC GetDeviceInfo.",
                recorded_at=now,
            )

            init_version = (
                remote_cfg.config_version
                if remote_cfg is not None
                else info.config_version
            )
            upsert_configuration(
                conn,
                device_id=device_id,
                ssid=remote_cfg.config.ssid if remote_cfg is not None else None,
                mac_address=(
                    remote_cfg.config.mac_address
                    if remote_cfg is not None
                    else clean_mac
                ),
                vlan_id=remote_cfg.config.vlan_id if remote_cfg is not None else None,
                location=(
                    remote_cfg.config.location
                    if remote_cfg is not None
                    else info.location
                ),
                device_type=(
                    remote_cfg.config.device_type
                    if remote_cfg is not None
                    else (info.device_type or "WLAN-AP")
                ),
                desired_version=init_version,
                applied_version=init_version,
                sync_status="SYNCED",
                last_synced_at=now,
            )
            create_event_log(
                conn,
                event_type="DEVICE_ONBOARDED",
                message=(
                    f"Onboarded device '{clean_name}' (DEVICE_ID={clean_uid}, "
                    f"management_ip={clean_ip}:{target_port})."
                ),
                device_id=device_id,
            )
            return device_id

        device_id = run_write_tx(self._db_path, _persist)
        return self.get_device(device_id)

    def get_device(self, device_id: int) -> DeviceDetails:
        """Retrieve details for a registered AP device by device_id."""

        def _read(conn: sqlite3.Connection) -> DeviceDetails:
            row = get_device_by_id(conn, device_id)
            if row is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            return _build_device_details(conn, row)

        return run_read_tx(self._db_path, _read)

    def list_devices(self) -> list[DeviceDetails]:
        """List all registered AP devices ordered by device_id."""

        def _read(conn: sqlite3.Connection) -> list[DeviceDetails]:
            return [_build_device_details(conn, row) for row in db_list_devices(conn)]

        return run_read_tx(self._db_path, _read)

    def update_device(
        self,
        device_id: int,
        device_name: str | None = None,
        mac_address: str | None | object = _UNSET,
        location: str | None | object = _UNSET,
        device_type: str | None | object = _UNSET,
        management_ip: str | None = None,
    ) -> DeviceDetails:
        """Update editable device metadata; management_ip is immutable."""
        if management_ip is not None:
            raise ImmutableFieldError(
                "management_ip is immutable after onboarding and cannot be modified."
            )

        clean_name = (
            validate_device_name(device_name) if device_name is not None else None
        )
        clean_mac = (
            validate_optional_mac(mac_address)  # type: ignore[arg-type]
            if mac_address is not _UNSET
            else _UNSET
        )
        clean_location = (
            (location.strip() or None)
            if location is not _UNSET and isinstance(location, str)
            else location
        )
        clean_type = (
            (device_type.strip() or None)
            if device_type is not _UNSET and isinstance(device_type, str)
            else device_type
        )

        def _update(conn: sqlite3.Connection) -> None:
            existing = get_device_by_id(conn, device_id)
            if existing is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            if clean_name is not None and clean_name != existing["device_name"]:
                dup = get_device_by_name(conn, clean_name)
                if dup is not None and int(dup["device_id"]) != device_id:
                    raise DeviceAlreadyExistsError(
                        f"Device name '{clean_name}' is already in use."
                    )

            try:
                db_update_device(
                    conn,
                    device_id=device_id,
                    device_name=clean_name,
                    mac_address=clean_mac,
                    location=clean_location,
                    device_type=clean_type,
                )
            except sqlite3.IntegrityError as exc:
                raise DeviceAlreadyExistsError(
                    "Device update conflicts with an existing device."
                ) from exc

            create_event_log(
                conn,
                event_type="DEVICE_UPDATED",
                message=f"Updated metadata for device ID {device_id}.",
                device_id=device_id,
            )

        run_write_tx(self._db_path, _update)
        return self.get_device(device_id)

    def delete_device(self, device_id: int) -> None:
        """Delete a device registration and cascade child controller tables."""
        device = self.get_device(device_id)

        def _delete(conn: sqlite3.Connection) -> None:
            if not db_delete_device(conn, device_id):
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            create_event_log(
                conn,
                event_type="DEVICE_DELETED",
                message=(
                    f"Deleted device '{device.device_name}' "
                    f"(ID {device_id}, IP={device.management_ip})."
                ),
                device_id=None,
            )

        run_write_tx(self._db_path, _delete)
