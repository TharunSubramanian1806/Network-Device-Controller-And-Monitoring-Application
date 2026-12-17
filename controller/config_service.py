"""Controller configuration CRUD, gRPC push, and persistent synchronization."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

from controller.config import ControllerSettings
from controller.db_session import run_read_tx, run_write_tx
from controller.device_service import validate_device_name, validate_optional_mac
from controller.exceptions import (
    ConfigurationDeliveryError,
    ConfigurationNotFoundError,
    ConfigurationValidationError,
    DeviceNotFoundError,
    DeviceUnreachableError,
    DeviceValidationError,
    GRPCCommunicationError,
    ImmutableFieldError,
)
from controller.grpc_client import (
    ControllerGrpcClient,
    RemoteConfigurationResult,
    RemoteDeviceConfig,
)
from database.configurations import (
    get_configuration_by_device,
    update_sync_state,
    upsert_configuration,
)
from database.devices import UNSET as _UNSET, get_device_by_id, update_device as db_update_device
from database.event_logs import create_event_log

_MAC_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


@dataclass(frozen=True, slots=True)
class DesiredConfigurationPayload:
    """Validated configuration payload pushed from controller to device."""

    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None


@dataclass(frozen=True, slots=True)
class DeviceConfigurationResult:
    """Persisted controller configuration, sync status, and optional live view."""

    config_id: int
    device_id: int
    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None
    desired_version: int
    applied_version: int
    sync_status: str
    last_sync_error: str | None
    last_synced_at: str | None
    updated_at: str | None
    live_reachable: bool | None = None
    live_config_version: int | None = None
    live_updated_at: str | None = None
    live_configuration: RemoteDeviceConfig | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_desired_configuration(
    device_name: str,
    mac_address: str | None,
    ssid: str | None,
    vlan_id: int | None,
    location: str | None,
    device_type: str | None,
    settings: ControllerSettings,
    management_ip: str | None = None,
) -> DesiredConfigurationPayload:
    """Validate all configurable AP parameters and reject management_ip edits."""
    if management_ip is not None:
        raise ImmutableFieldError(
            "management_ip is immutable after onboarding and cannot be modified."
        )

    try:
        clean_name = validate_device_name(device_name)
        clean_mac = validate_optional_mac(mac_address)
    except DeviceValidationError as exc:
        raise ConfigurationValidationError(str(exc)) from exc

    clean_ssid: str | None = None
    if ssid is not None:
        if not isinstance(ssid, str):
            raise ConfigurationValidationError("ssid must be a string.")
        stripped_ssid = ssid.strip()
        if stripped_ssid:
            if not (
                settings.min_ssid_length <= len(stripped_ssid) <= settings.max_ssid_length
            ):
                raise ConfigurationValidationError(
                    f"ssid length must be between {settings.min_ssid_length} and "
                    f"{settings.max_ssid_length} characters."
                )
            clean_ssid = stripped_ssid

    clean_vlan: int | None = None
    if vlan_id is not None:
        if isinstance(vlan_id, bool) or not isinstance(vlan_id, int):
            raise ConfigurationValidationError("vlan_id must be an integer.")
        if not (settings.min_vlan_id <= vlan_id <= settings.max_vlan_id):
            raise ConfigurationValidationError(
                f"vlan_id must be between {settings.min_vlan_id} and "
                f"{settings.max_vlan_id}."
            )
        clean_vlan = vlan_id

    clean_location: str | None = None
    if location is not None:
        if not isinstance(location, str):
            raise ConfigurationValidationError("location must be a string or null.")
        stripped_loc = location.strip()
        if len(stripped_loc) > 128:
            raise ConfigurationValidationError("location must be at most 128 characters.")
        clean_location = stripped_loc or None

    clean_type: str | None = None
    if device_type is not None:
        if not isinstance(device_type, str):
            raise ConfigurationValidationError("device_type must be a string or null.")
        stripped_type = device_type.strip()
        if len(stripped_type) > 64:
            raise ConfigurationValidationError(
                "device_type must be at most 64 characters."
            )
        clean_type = stripped_type or None

    return DesiredConfigurationPayload(
        device_name=clean_name,
        mac_address=clean_mac,
        ssid=clean_ssid,
        vlan_id=clean_vlan,
        location=clean_location,
        device_type=clean_type,
    )


def _to_result(
    device_row: sqlite3.Row,
    cfg_row: sqlite3.Row,
    live: RemoteConfigurationResult | None = None,
    live_reachable: bool | None = None,
) -> DeviceConfigurationResult:
    """Assemble DeviceConfigurationResult from SQLite rows and optional live state."""
    return DeviceConfigurationResult(
        config_id=int(cfg_row["config_id"]),
        device_id=int(cfg_row["device_id"]),
        device_name=str(device_row["device_name"]),
        mac_address=cfg_row["mac_address"],
        ssid=cfg_row["ssid"],
        vlan_id=int(cfg_row["vlan_id"]) if cfg_row["vlan_id"] is not None else None,
        location=cfg_row["location"],
        device_type=cfg_row["device_type"],
        desired_version=int(cfg_row["desired_version"]),
        applied_version=int(cfg_row["applied_version"]),
        sync_status=str(cfg_row["sync_status"]),
        last_sync_error=cfg_row["last_sync_error"],
        last_synced_at=cfg_row["last_synced_at"],
        updated_at=cfg_row["updated_at"],
        live_reachable=live_reachable,
        live_config_version=live.config_version if live is not None else None,
        live_updated_at=live.updated_at if live is not None else None,
        live_configuration=live.config if live is not None else None,
    )


class ConfigurationService:
    """Manages persistent desired configurations and gRPC device synchronization."""

    def __init__(
        self,
        settings: ControllerSettings,
        grpc_client: ControllerGrpcClient,
        db_path: str | Path | None = None,
    ) -> None:
        self._settings = settings
        self._grpc_client = grpc_client
        self._db_path = db_path

    def get_configuration(
        self,
        device_id: int,
        fetch_live: bool = True,
    ) -> DeviceConfigurationResult:
        """Retrieve desired config from SQLite and live config via gRPC if reachable."""

        def _read(conn: sqlite3.Connection) -> tuple[sqlite3.Row, sqlite3.Row]:
            dev_row = get_device_by_id(conn, device_id)
            if dev_row is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            cfg_row = get_configuration_by_device(conn, device_id)
            if cfg_row is None:
                raise ConfigurationNotFoundError(
                    f"No configuration stored for device ID {device_id}."
                )
            return dev_row, cfg_row

        dev_row, cfg_row = run_read_tx(self._db_path, _read)

        live: RemoteConfigurationResult | None = None
        live_reachable: bool | None = None
        if fetch_live and dev_row["management_ip"]:
            try:
                live = self._grpc_client.get_configuration(
                    management_ip=str(dev_row["management_ip"]),
                    grpc_port=int(dev_row["grpc_port"]),
                    timeout=self._settings.grpc_timeout_seconds,
                )
                live_reachable = True
            except GRPCCommunicationError:
                live_reachable = False

        return _to_result(dev_row, cfg_row, live=live, live_reachable=live_reachable)

    def update_configuration(
        self,
        device_id: int,
        device_name: str | None = None,
        mac_address: str | None | object = _UNSET,
        ssid: str | None | object = _UNSET,
        vlan_id: int | None | object = _UNSET,
        location: str | None | object = _UNSET,
        device_type: str | None | object = _UNSET,
        management_ip: str | None = None,
    ) -> DeviceConfigurationResult:
        """Persist desired configuration as OUT_OF_SYNC, push via gRPC, and verify ack."""

        def _load_existing(conn: sqlite3.Connection) -> tuple[sqlite3.Row, sqlite3.Row | None]:
            dev_row = get_device_by_id(conn, device_id)
            if dev_row is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            return dev_row, get_configuration_by_device(conn, device_id)

        dev_row, existing_cfg = run_read_tx(self._db_path, _load_existing)
        effective_name = (
            str(dev_row["device_name"]) if device_name is None else device_name
        )
        effective_mac = (
            (existing_cfg["mac_address"] if existing_cfg is not None else dev_row["mac_address"])
            if mac_address is _UNSET
            else mac_address
        )
        effective_ssid = (
            (existing_cfg["ssid"] if existing_cfg is not None else None)
            if ssid is _UNSET
            else ssid
        )
        effective_vlan = (
            (existing_cfg["vlan_id"] if existing_cfg is not None else None)
            if vlan_id is _UNSET
            else vlan_id
        )
        effective_location = (
            (existing_cfg["location"] if existing_cfg is not None else dev_row["location"])
            if location is _UNSET
            else location
        )
        effective_type = (
            (existing_cfg["device_type"] if existing_cfg is not None else dev_row["device_type"])
            if device_type is _UNSET
            else device_type
        )

        payload = validate_desired_configuration(
            device_name=effective_name,
            mac_address=effective_mac,  # type: ignore[arg-type]
            ssid=effective_ssid,  # type: ignore[arg-type]
            vlan_id=effective_vlan,  # type: ignore[arg-type]
            location=effective_location,  # type: ignore[arg-type]
            device_type=effective_type,  # type: ignore[arg-type]
            settings=self._settings,
            management_ip=management_ip,
        )
        next_version = (
            (int(existing_cfg["desired_version"]) if existing_cfg is not None else 0) + 1
        )

        def _persist_desired(conn: sqlite3.Connection) -> tuple[sqlite3.Row, sqlite3.Row]:
            if get_device_by_id(conn, device_id) is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")

            db_update_device(
                conn,
                device_id=device_id,
                device_name=payload.device_name,
                mac_address=payload.mac_address,
                location=payload.location,
                device_type=payload.device_type,
            )
            saved_cfg = upsert_configuration(
                conn,
                device_id=device_id,
                ssid=payload.ssid,
                mac_address=payload.mac_address,
                vlan_id=payload.vlan_id,
                location=payload.location,
                device_type=payload.device_type,
                desired_version=next_version,
                sync_status="OUT_OF_SYNC",
                last_sync_error=None,
            )
            if saved_cfg is None:
                raise ConfigurationNotFoundError(
                    f"Failed to persist configuration for device {device_id}."
                )
            create_event_log(
                conn,
                event_type="CONFIG_UPDATED",
                message=(
                    f"Saved desired configuration v{next_version} for device {device_id} "
                    f"(ssid={payload.ssid}, vlan_id={payload.vlan_id})."
                ),
                device_id=device_id,
            )
            updated_dev = get_device_by_id(conn, device_id)
            assert updated_dev is not None
            return updated_dev, saved_cfg

        updated_dev, saved_cfg = run_write_tx(self._db_path, _persist_desired)
        return self._deliver_and_record(
            device_id=device_id,
            management_ip=updated_dev["management_ip"],
            grpc_port=int(updated_dev["grpc_port"]),
            desired_version=next_version,
            payload=payload,
            dev_row=updated_dev,
            saved_cfg=saved_cfg,
            resync=False,
        )

    def resync_device(self, device_id: int) -> DeviceConfigurationResult | None:
        """Push stored desired configuration if device is OUT_OF_SYNC or DEVICE_UNREACHABLE."""

        def _load(conn: sqlite3.Connection) -> tuple[sqlite3.Row, sqlite3.Row] | None:
            dev_row = get_device_by_id(conn, device_id)
            cfg_row = get_configuration_by_device(conn, device_id)
            if dev_row is None or cfg_row is None:
                return None
            if (
                str(cfg_row["sync_status"]) == "SYNCED"
                and int(cfg_row["applied_version"]) == int(cfg_row["desired_version"])
            ):
                return None
            return dev_row, cfg_row

        loaded = run_read_tx(self._db_path, _load)
        if loaded is None:
            return None

        dev_row, cfg_row = loaded
        desired_version = max(1, int(cfg_row["desired_version"]))
        payload = DesiredConfigurationPayload(
            device_name=str(dev_row["device_name"]),
            mac_address=cfg_row["mac_address"],
            ssid=cfg_row["ssid"],
            vlan_id=int(cfg_row["vlan_id"]) if cfg_row["vlan_id"] is not None else None,
            location=cfg_row["location"],
            device_type=cfg_row["device_type"],
        )
        return self._deliver_and_record(
            device_id=device_id,
            management_ip=dev_row["management_ip"],
            grpc_port=int(dev_row["grpc_port"]),
            desired_version=desired_version,
            payload=payload,
            dev_row=dev_row,
            saved_cfg=cfg_row,
            resync=True,
        )

    def _deliver_and_record(
        self,
        device_id: int,
        management_ip: str | None,
        grpc_port: int,
        desired_version: int,
        payload: DesiredConfigurationPayload,
        dev_row: sqlite3.Row,
        saved_cfg: sqlite3.Row,
        resync: bool,
    ) -> DeviceConfigurationResult:
        """Deliver ApplyConfiguration via gRPC and persist SYNCED/failure status."""
        if not management_ip:
            err_msg = f"Device {device_id} has no management_ip configured."
            failed_row = self._record_sync_failure(
                device_id,
                sync_status="DEVICE_UNREACHABLE",
                error_message=err_msg,
            )
            raise DeviceUnreachableError(
                err_msg,
                saved_configuration=_to_result(dev_row, failed_row),
            )

        remote_cfg = RemoteDeviceConfig(
            device_name=payload.device_name,
            mac_address=payload.mac_address,
            ssid=payload.ssid,
            vlan_id=payload.vlan_id,
            location=payload.location,
            device_type=payload.device_type,
        )
        try:
            ack = self._grpc_client.apply_configuration(
                management_ip=str(management_ip),
                grpc_port=grpc_port,
                desired_version=desired_version,
                config=remote_cfg,
                timeout=self._settings.grpc_timeout_seconds,
            )
        except DeviceUnreachableError as exc:
            failed_row = self._record_sync_failure(
                device_id,
                sync_status="DEVICE_UNREACHABLE",
                error_message=str(exc),
            )
            raise DeviceUnreachableError(
                f"Desired configuration v{desired_version} saved in controller, "
                f"but device {device_id} is unreachable: {exc}",
                saved_configuration=_to_result(dev_row, failed_row),
            ) from exc
        except GRPCCommunicationError as exc:
            failed_row = self._record_sync_failure(
                device_id,
                sync_status="OUT_OF_SYNC",
                error_message=str(exc),
            )
            raise ConfigurationDeliveryError(
                str(exc),
                saved_configuration=_to_result(dev_row, failed_row),
            ) from exc

        if not ack.success or ack.applied_version != desired_version:
            reason = (
                ack.message
                if not ack.success
                else (
                    f"Version mismatch: expected v{desired_version}, "
                    f"device reported v{ack.applied_version}."
                )
            )
            failed_row = self._record_sync_failure(
                device_id,
                sync_status="OUT_OF_SYNC",
                error_message=reason,
            )
            raise ConfigurationDeliveryError(
                reason,
                saved_configuration=_to_result(dev_row, failed_row),
            )

        now = _utc_now_iso()

        def _mark_synced(conn: sqlite3.Connection) -> sqlite3.Row:
            update_sync_state(
                conn,
                device_id=device_id,
                sync_status="SYNCED",
                applied_version=ack.applied_version,
                last_sync_error=None,
                last_synced_at=now,
            )
            create_event_log(
                conn,
                event_type="CONFIG_RESYNCED" if resync else "CONFIG_APPLIED",
                message=(
                    f"Device {device_id} acknowledged configuration v{ack.applied_version}."
                ),
                device_id=device_id,
            )
            row = get_configuration_by_device(conn, device_id)
            assert row is not None
            return row

        synced_row = run_write_tx(self._db_path, _mark_synced)
        return _to_result(
            dev_row,
            synced_row,
            live_reachable=True,
            live=RemoteConfigurationResult(
                config=remote_cfg,
                config_version=ack.applied_version,
                updated_at=ack.updated_at,
            ),
        )

    def _record_sync_failure(
        self,
        device_id: int,
        sync_status: str,
        error_message: str,
    ) -> sqlite3.Row:
        """Persist OUT_OF_SYNC or DEVICE_UNREACHABLE and log CONFIG_FAILED."""

        def _write(conn: sqlite3.Connection) -> sqlite3.Row:
            update_sync_state(
                conn,
                device_id=device_id,
                sync_status=sync_status,
                last_sync_error=error_message,
            )
            create_event_log(
                conn,
                event_type="CONFIG_FAILED",
                message=(
                    f"Configuration delivery failed for device {device_id} "
                    f"[{sync_status}]: {error_message}"
                ),
                device_id=device_id,
            )
            row = get_configuration_by_device(conn, device_id)
            assert row is not None
            return row

        return run_write_tx(self._db_path, _write)
