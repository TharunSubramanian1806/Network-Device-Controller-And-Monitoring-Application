"""Controller-initiated Echo health monitoring, history, and auto-resync."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3

from controller.config_service import ConfigurationService
from controller.db_session import run_read_tx, run_write_tx
from controller.exceptions import (
    ConfigurationDeliveryError,
    DeviceNotFoundError,
    GRPCCommunicationError,
)
from controller.grpc_client import ControllerGrpcClient
from database.configurations import get_configuration_by_device, list_configurations
from database.device_status import (
    get_device_status,
    list_device_statuses,
    upsert_device_status,
)
from database.devices import get_device_by_id, list_devices
from database.event_logs import create_event_log
from database.status_history import (
    count_status_history_by_device,
    create_status_history,
    get_status_history_by_device,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DeviceStatusRecord:
    """Current health status for a registered device."""

    device_id: int
    status: str
    consecutive_failures: int
    last_heartbeat: str | None
    last_status_change: str | None


@dataclass(frozen=True, slots=True)
class StatusHistoryRecord:
    """Single status transition entry from device_status_history."""

    history_id: int
    device_id: int
    previous_status: str | None
    new_status: str
    reason: str | None
    recorded_at: str | None


@dataclass(frozen=True, slots=True)
class MonitoringSummary:
    """Aggregated device health and configuration synchronization counts."""

    total_devices: int
    online: int
    offline: int
    unknown: int
    synced: int
    out_of_sync: int
    device_unreachable: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StatusService:
    """Monitors devices via controller-initiated Echo RPCs and tracks history."""

    def __init__(
        self,
        grpc_client: ControllerGrpcClient,
        config_service: ConfigurationService,
        db_path: str | Path | None = None,
        echo_timeout_seconds: float = 5.0,
        offline_failure_threshold: int = 2,
    ) -> None:
        if echo_timeout_seconds <= 0:
            raise ValueError("echo_timeout_seconds must be positive.")
        if offline_failure_threshold < 1:
            raise ValueError("offline_failure_threshold must be >= 1.")

        self._grpc_client = grpc_client
        self._config_service = config_service
        self._db_path = db_path
        self._echo_timeout_seconds = echo_timeout_seconds
        self._offline_failure_threshold = offline_failure_threshold

    def check_device_health(self, device_id: int) -> DeviceStatusRecord:
        """Send an Echo RPC to device_id, update health status, and resync if needed."""
        device = run_read_tx(
            self._db_path,
            lambda conn: get_device_by_id(conn, device_id),
        )
        if device is None:
            raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")

        management_ip = device["management_ip"]
        grpc_port = int(device["grpc_port"])
        now = _utc_now_iso()

        if not management_ip:
            return self._record_echo_failure(
                device_id=device_id,
                now=now,
                reason="missing management_ip",
            )

        try:
            echo_result = self._grpc_client.echo(
                management_ip=str(management_ip),
                grpc_port=grpc_port,
                timeout=self._echo_timeout_seconds,
            )
            if not echo_result.alive:
                return self._record_echo_failure(
                    device_id=device_id,
                    now=now,
                    reason="device reported alive=false",
                )
        except GRPCCommunicationError as exc:
            return self._record_echo_failure(
                device_id=device_id,
                now=now,
                reason=str(exc),
            )

        record, needs_resync = self._record_echo_success(device_id=device_id, now=now)
        if needs_resync:
            try:
                self._config_service.resync_device(device_id)
            except (GRPCCommunicationError, ConfigurationDeliveryError) as exc:
                logger.warning(
                    "Auto-resync for device %s failed after Echo: %s",
                    device_id,
                    exc,
                )
        return record

    def _record_echo_success(
        self,
        device_id: int,
        now: str,
    ) -> tuple[DeviceStatusRecord, bool]:
        """Mark device ONLINE, reset failures, record transition, and check sync."""

        def _write(conn: sqlite3.Connection) -> tuple[DeviceStatusRecord, bool]:
            if get_device_by_id(conn, device_id) is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")

            existing = get_device_status(conn, device_id)
            prev_status = str(existing["status"]) if existing is not None else "UNKNOWN"
            prev_change = existing["last_status_change"] if existing is not None else None
            changed = prev_status != "ONLINE"
            status_change_ts = now if changed else prev_change

            upsert_device_status(
                conn,
                device_id=device_id,
                status="ONLINE",
                last_heartbeat=now,
                consecutive_failures=0,
                last_status_change=status_change_ts,
            )

            if changed:
                create_status_history(
                    conn,
                    device_id=device_id,
                    previous_status=prev_status,
                    new_status="ONLINE",
                    reason="Echo check succeeded.",
                    recorded_at=now,
                )
                create_event_log(
                    conn,
                    event_type="STATUS_CHANGE",
                    message=(
                        f"Device {device_id} transitioned from {prev_status} to ONLINE."
                    ),
                    device_id=device_id,
                )

            cfg_row = get_configuration_by_device(conn, device_id)
            needs_resync = cfg_row is not None and str(cfg_row["sync_status"]) in (
                "OUT_OF_SYNC",
                "DEVICE_UNREACHABLE",
            )
            record = DeviceStatusRecord(
                device_id=device_id,
                status="ONLINE",
                consecutive_failures=0,
                last_heartbeat=now,
                last_status_change=status_change_ts,
            )
            return record, needs_resync

        return run_write_tx(self._db_path, _write)

    def _record_echo_failure(
        self,
        device_id: int,
        now: str,
        reason: str,
    ) -> DeviceStatusRecord:
        """Increment failure count and transition to OFFLINE on threshold."""

        def _write(conn: sqlite3.Connection) -> DeviceStatusRecord:
            if get_device_by_id(conn, device_id) is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")

            existing = get_device_status(conn, device_id)
            prev_status = str(existing["status"]) if existing is not None else "UNKNOWN"
            prev_failures = (
                int(existing["consecutive_failures"]) if existing is not None else 0
            )
            prev_hb = existing["last_heartbeat"] if existing is not None else None
            prev_change = existing["last_status_change"] if existing is not None else None

            failures = prev_failures + 1
            new_status = (
                "OFFLINE"
                if failures >= self._offline_failure_threshold
                else prev_status
            )
            changed = new_status != prev_status
            status_change_ts = now if changed else prev_change

            upsert_device_status(
                conn,
                device_id=device_id,
                status=new_status,
                last_heartbeat=prev_hb,
                consecutive_failures=failures,
                last_status_change=status_change_ts,
            )

            if changed:
                create_status_history(
                    conn,
                    device_id=device_id,
                    previous_status=prev_status,
                    new_status=new_status,
                    reason=(
                        f"{failures} consecutive failed Echo checks ({reason})."
                    ),
                    recorded_at=now,
                )
                create_event_log(
                    conn,
                    event_type="STATUS_CHANGE",
                    message=(
                        f"Device {device_id} transitioned from {prev_status} to {new_status} "
                        f"after {failures} consecutive failed Echo checks."
                    ),
                    device_id=device_id,
                )

            return DeviceStatusRecord(
                device_id=device_id,
                status=new_status,
                consecutive_failures=failures,
                last_heartbeat=prev_hb,
                last_status_change=status_change_ts,
            )

        return run_write_tx(self._db_path, _write)

    def list_registered_device_ids(self) -> list[int]:
        """Return all registered device IDs for periodic monitoring."""
        return run_read_tx(
            self._db_path,
            lambda conn: [int(row["device_id"]) for row in list_devices(conn)],
        )

    def get_status(self, device_id: int) -> DeviceStatusRecord:
        """Retrieve current health status for a registered device."""

        def _read(conn: sqlite3.Connection) -> DeviceStatusRecord:
            if get_device_by_id(conn, device_id) is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            row = get_device_status(conn, device_id)
            if row is None:
                return DeviceStatusRecord(
                    device_id=device_id,
                    status="UNKNOWN",
                    consecutive_failures=0,
                    last_heartbeat=None,
                    last_status_change=None,
                )
            return DeviceStatusRecord(
                device_id=int(row["device_id"]),
                status=str(row["status"]),
                consecutive_failures=int(row["consecutive_failures"]),
                last_heartbeat=row["last_heartbeat"],
                last_status_change=row["last_status_change"],
            )

        return run_read_tx(self._db_path, _read)

    def get_status_history(
        self,
        device_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[StatusHistoryRecord], int]:
        """Return newest-first status history records and total count for device_id."""

        def _read(conn: sqlite3.Connection) -> tuple[list[StatusHistoryRecord], int]:
            if get_device_by_id(conn, device_id) is None:
                raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")
            rows = get_status_history_by_device(
                conn,
                device_id=device_id,
                limit=limit,
                offset=offset,
            )
            total = count_status_history_by_device(conn, device_id=device_id)
            records = [
                StatusHistoryRecord(
                    history_id=int(row["history_id"]),
                    device_id=int(row["device_id"]),
                    previous_status=row["previous_status"],
                    new_status=str(row["new_status"]),
                    reason=row["reason"],
                    recorded_at=row["recorded_at"],
                )
                for row in rows
            ]
            return records, total

        return run_read_tx(self._db_path, _read)

    def get_monitoring_summary(self) -> MonitoringSummary:
        """Compute aggregate device health and config sync summary counts."""

        def _read(conn: sqlite3.Connection) -> MonitoringSummary:
            devices = list_devices(conn)
            statuses = {
                int(row["device_id"]): str(row["status"])
                for row in list_device_statuses(conn)
            }
            configs = {
                int(row["device_id"]): str(row["sync_status"])
                for row in list_configurations(conn)
            }

            online = offline = unknown = 0
            synced = out_of_sync = unreachable = 0
            for dev in devices:
                did = int(dev["device_id"])
                st = statuses.get(did, "UNKNOWN")
                if st == "ONLINE":
                    online += 1
                elif st == "OFFLINE":
                    offline += 1
                else:
                    unknown += 1

                sync = configs.get(did, "OUT_OF_SYNC")
                if sync == "SYNCED":
                    synced += 1
                elif sync == "DEVICE_UNREACHABLE":
                    unreachable += 1
                else:
                    out_of_sync += 1

            return MonitoringSummary(
                total_devices=len(devices),
                online=online,
                offline=offline,
                unknown=unknown,
                synced=synced,
                out_of_sync=out_of_sync,
                device_unreachable=unreachable,
            )

        return run_read_tx(self._db_path, _read)


class AsyncHealthMonitor:
    """Asynchronous background monitor running concurrent Echo checks per interval."""

    def __init__(
        self,
        status_service: StatusService,
        check_interval_seconds: float = 60.0,
    ) -> None:
        if check_interval_seconds <= 0:
            raise ValueError("check_interval_seconds must be positive.")
        self._status_service = status_service
        self._check_interval_seconds = check_interval_seconds
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Return True while the asyncio monitoring task is active."""
        return self._task is not None and not self._task.done()

    async def run_once(self) -> None:
        """Check all registered devices concurrently without blocking the event loop."""
        device_ids = await asyncio.to_thread(
            self._status_service.list_registered_device_ids
        )
        if not device_ids:
            return

        results = await asyncio.gather(
            *(
                asyncio.to_thread(self._status_service.check_device_health, dev_id)
                for dev_id in device_ids
            ),
            return_exceptions=True,
        )
        for dev_id, result in zip(device_ids, results):
            if isinstance(result, Exception):
                logger.warning("Health check error for device %s: %s", dev_id, result)

    async def start(self) -> None:
        """Start the background asyncio health monitoring task."""
        if self.is_running:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(
            self._monitor_loop(),
            name="wlc-async-health-monitor",
        )

    async def stop(self) -> None:
        """Stop the background monitoring task and await clean cancellation."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _monitor_loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._check_interval_seconds,
                )
                break
            except TimeoutError:
                try:
                    await self.run_once()
                except Exception:
                    logger.exception("Unexpected error during health monitoring cycle.")
