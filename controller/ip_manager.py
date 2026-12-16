"""Controller IP Address Management (IPAM) service."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from typing import TypeVar

from controller.exceptions import (
    DeviceAlreadyAllocatedError,
    DeviceNotFoundError,
    DuplicateAllocationError,
    IPAMDatabaseError,
    IPAMError,
    NoActiveAllocationError,
)
from controller.ip_pool import IPPool
from database.db import DEFAULT_TIMEOUT_SECONDS, close_connection, get_connection
from database.devices import get_device_by_id
from database.event_logs import create_event_log
from database.ip_allocations import (
    create_ip_allocation,
    get_active_allocation_by_device,
    get_active_ip_addresses,
    get_allocation_history_by_device,
    get_ip_allocation_by_id,
    list_active_ip_allocations,
    release_allocation_by_id,
)

ConnectionFactory = Callable[[], sqlite3.Connection]
_T = TypeVar("_T")
_SQLITE_CONSTRAINT_UNIQUE = getattr(sqlite3, "SQLITE_CONSTRAINT_UNIQUE", 2067)


@dataclass(frozen=True, slots=True)
class IPAllocationResult:
    """Immutable view of an IP allocation record."""

    allocation_id: int
    device_id: int
    ip_address: str
    allocation_status: str
    allocated_at: str | None
    released_at: str | None = None


def _row_to_result(row: sqlite3.Row) -> IPAllocationResult:
    """Convert a sqlite3.Row from ip_allocations into an IPAllocationResult."""
    return IPAllocationResult(
        allocation_id=int(row["allocation_id"]),
        device_id=int(row["device_id"]),
        ip_address=str(row["ip_address"]),
        allocation_status=str(row["allocation_status"]),
        allocated_at=row["allocated_at"],
        released_at=row["released_at"],
    )


def _require_device(connection: sqlite3.Connection, device_id: int) -> None:
    """Verify the device exists in devices or raise DeviceNotFoundError."""
    if get_device_by_id(connection, device_id) is None:
        raise DeviceNotFoundError(f"Device with ID {device_id} was not found.")


def _map_integrity_error(exc: sqlite3.IntegrityError) -> IPAMError:
    """Map SQLite IntegrityError precisely without misclassifying FK/CHECK errors."""
    message = str(exc)
    error_code = getattr(exc, "sqlite_errorcode", None)
    is_unique = (
        error_code == _SQLITE_CONSTRAINT_UNIQUE
        or "UNIQUE constraint failed" in message
    )

    if is_unique and "ip_allocations.device_id" in message:
        return DeviceAlreadyAllocatedError(
            "Device already has an active IP allocation."
        )
    if is_unique and "ip_allocations.ip_address" in message:
        return DuplicateAllocationError(
            "IP address is already actively allocated to another device."
        )

    return IPAMDatabaseError(f"Database integrity constraint failed: {exc}")


class IPManager:
    """Service coordinating IPv4 pool selection, SQLite persistence, and event logs."""

    def __init__(
        self,
        ip_pool: IPPool,
        db_path: str | Path | None = None,
        connection_factory: ConnectionFactory | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """Initialize IPManager with an IPPool and injected DB path or factory."""
        if db_path is not None and connection_factory is not None:
            raise ValueError(
                "Provide either db_path or connection_factory, not both."
            )
        if timeout <= 0:
            raise ValueError("timeout must be a positive number of seconds.")

        self._ip_pool = ip_pool
        self._db_path = db_path
        self._connection_factory = connection_factory
        self._timeout = timeout

    def _open_connection(self, isolation_level: str | None) -> sqlite3.Connection:
        """Open a configured SQLite connection using the injected path or factory."""
        try:
            if self._connection_factory is not None:
                connection = self._connection_factory()
                if connection.row_factory is None:
                    connection.row_factory = sqlite3.Row
                if not connection.in_transaction:
                    connection.execute("PRAGMA foreign_keys = ON;")
                return connection

            return get_connection(
                db_path=self._db_path,
                timeout=self._timeout,
                isolation_level=isolation_level,
            )
        except sqlite3.Error as exc:
            raise IPAMDatabaseError(
                f"Failed to open database connection: {exc}"
            ) from exc

    @staticmethod
    def _safe_rollback(connection: sqlite3.Connection) -> None:
        """Roll back an active transaction without masking the original error."""
        try:
            if connection.in_transaction:
                connection.execute("ROLLBACK;")
        except sqlite3.Error:
            pass

    def _run_write(self, operation: Callable[[sqlite3.Connection], _T]) -> _T:
        """Execute a write operation inside an explicit BEGIN IMMEDIATE transaction."""
        connection = self._open_connection(isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE;")
            result = operation(connection)
            connection.execute("COMMIT;")
            return result
        except IPAMError:
            self._safe_rollback(connection)
            raise
        except sqlite3.IntegrityError as exc:
            self._safe_rollback(connection)
            raise _map_integrity_error(exc) from exc
        except sqlite3.Error as exc:
            self._safe_rollback(connection)
            raise IPAMDatabaseError(f"Database write failed: {exc}") from exc
        except Exception:
            self._safe_rollback(connection)
            raise
        finally:
            close_connection(connection)

    def _run_read(self, operation: Callable[[sqlite3.Connection], _T]) -> _T:
        """Execute a read operation on a fresh connection and close it safely."""
        connection = self._open_connection(isolation_level="")
        try:
            return operation(connection)
        except IPAMError:
            raise
        except sqlite3.Error as exc:
            raise IPAMDatabaseError(f"Database read failed: {exc}") from exc
        finally:
            close_connection(connection)

    def allocate_ip(self, device_id: int) -> IPAllocationResult:
        """Allocate the lowest available IP to device_id and log IP_ALLOCATED."""

        def _allocate(connection: sqlite3.Connection) -> IPAllocationResult:
            _require_device(connection, device_id)
            if get_active_allocation_by_device(connection, device_id) is not None:
                raise DeviceAlreadyAllocatedError(
                    f"Device {device_id} already has an active IP allocation."
                )

            active_ips = get_active_ip_addresses(connection)
            selected_ip = self._ip_pool.next_available_ip(active_ips)
            allocation_id = create_ip_allocation(
                connection,
                device_id=device_id,
                ip_address=selected_ip,
                allocation_status="ALLOCATED",
            )
            create_event_log(
                connection,
                event_type="IP_ALLOCATED",
                message=f"Allocated IP {selected_ip} to device {device_id}.",
                device_id=device_id,
            )
            row = get_ip_allocation_by_id(connection, allocation_id)
            if row is None:
                raise IPAMDatabaseError(
                    f"Newly created allocation {allocation_id} could not be retrieved."
                )
            return _row_to_result(row)

        return self._run_write(_allocate)

    def release_ip(self, device_id: int) -> IPAllocationResult:
        """Release the active IP of device_id, preserving history, and log IP_RELEASED."""

        def _release(connection: sqlite3.Connection) -> IPAllocationResult:
            _require_device(connection, device_id)
            active = get_active_allocation_by_device(connection, device_id)
            if active is None:
                raise NoActiveAllocationError(
                    f"Device {device_id} has no active IP allocation to release."
                )

            allocation_id = int(active["allocation_id"])
            if not release_allocation_by_id(connection, allocation_id):
                raise NoActiveAllocationError(
                    f"Allocation {allocation_id} for device {device_id} is not active."
                )

            released_ip = str(active["ip_address"])
            create_event_log(
                connection,
                event_type="IP_RELEASED",
                message=f"Released IP {released_ip} from device {device_id}.",
                device_id=device_id,
            )
            row = get_ip_allocation_by_id(connection, allocation_id)
            if row is None:
                raise IPAMDatabaseError(
                    f"Released allocation {allocation_id} could not be retrieved."
                )
            return _row_to_result(row)

        return self._run_write(_release)

    def get_active_ip(self, device_id: int) -> IPAllocationResult | None:
        """Return the active allocation record for device_id, or None if unallocated."""

        def _fetch(connection: sqlite3.Connection) -> IPAllocationResult | None:
            _require_device(connection, device_id)
            row = get_active_allocation_by_device(connection, device_id)
            return _row_to_result(row) if row is not None else None

        return self._run_read(_fetch)

    def get_allocation_history(self, device_id: int) -> list[IPAllocationResult]:
        """Return all historical and active allocations for device_id."""

        def _fetch(connection: sqlite3.Connection) -> list[IPAllocationResult]:
            _require_device(connection, device_id)
            rows = get_allocation_history_by_device(connection, device_id)
            return [_row_to_result(row) for row in rows]

        return self._run_read(_fetch)

    def list_active_allocations(self) -> list[IPAllocationResult]:
        """Return all currently active IP allocations across all devices."""

        def _fetch(connection: sqlite3.Connection) -> list[IPAllocationResult]:
            rows = list_active_ip_allocations(connection)
            return [_row_to_result(row) for row in rows]

        return self._run_read(_fetch)

    def list_available_ips(self) -> list[str]:
        """Return all currently available IPv4 addresses in the configured pool."""

        def _fetch(connection: sqlite3.Connection) -> list[str]:
            active_ips = get_active_ip_addresses(connection)
            return self._ip_pool.available_ips(active_ips)

        return self._run_read(_fetch)
