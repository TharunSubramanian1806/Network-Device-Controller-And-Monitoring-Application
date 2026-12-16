"""Unit and concurrency tests for the IPManager service."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import threading

import pytest

from controller.exceptions import (
    DeviceAlreadyAllocatedError,
    DeviceNotFoundError,
    DuplicateAllocationError,
    IPAMDatabaseError,
    IPPoolExhaustedError,
    NoActiveAllocationError,
)
from controller.ip_manager import IPAllocationResult, IPManager
from controller.ip_pool import IPPool
from database.db import close_connection, get_connection
from database.devices import create_device
from database.event_logs import get_events_by_device
from database.init_db import initialize_database


def _register_devices(db_path: Path, count: int) -> list[int]:
    """Create and commit count test devices in a temporary SQLite database."""
    connection = get_connection(db_path)
    try:
        device_ids = [
            create_device(connection, f"ap-{i}", f"cid-{i}")
            for i in range(1, count + 1)
        ]
        connection.commit()
        return device_ids
    finally:
        close_connection(connection)


@pytest.fixture
def temp_ipam_env(tmp_path: Path) -> tuple[Path, IPPool, IPManager, list[int]]:
    """Provide an isolated temp DB, IPPool, IPManager, and three registered devices."""
    db_path = tmp_path / "test_ipam.db"
    initialize_database(db_path)
    device_ids = _register_devices(db_path, 3)
    pool = IPPool(
        "192.168.10.0/24",
        start_ip="192.168.10.100",
        end_ip="192.168.10.102",
    )
    manager = IPManager(ip_pool=pool, db_path=db_path)
    return db_path, pool, manager, device_ids


def test_successful_allocation_and_event_logging(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """allocate_ip assigns the lowest IP, commits, and records IP_ALLOCATED event."""
    db_path, _, manager, device_ids = temp_ipam_env

    result = manager.allocate_ip(device_ids[0])

    assert isinstance(result, IPAllocationResult)
    assert result.device_id == device_ids[0]
    assert result.ip_address == "192.168.10.100"
    assert result.allocation_status == "ALLOCATED"
    assert result.allocated_at is not None
    assert result.released_at is None

    active = manager.get_active_ip(device_ids[0])
    assert active == result
    assert manager.list_active_allocations() == [result]
    assert manager.list_available_ips() == ["192.168.10.101", "192.168.10.102"]

    conn = get_connection(db_path)
    try:
        events = get_events_by_device(conn, device_ids[0])
        assert len(events) == 1
        assert events[0]["event_type"] == "IP_ALLOCATED"
        assert "192.168.10.100" in events[0]["message"]
    finally:
        close_connection(conn)


def test_successful_release_preserves_history_and_logs_event(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """release_ip marks RELEASED with timestamp, keeps history, and logs IP_RELEASED."""
    db_path, _, manager, device_ids = temp_ipam_env

    allocated = manager.allocate_ip(device_ids[0])
    released = manager.release_ip(device_ids[0])

    assert released.allocation_id == allocated.allocation_id
    assert released.allocation_status == "RELEASED"
    assert released.released_at is not None
    assert manager.get_active_ip(device_ids[0]) is None
    assert manager.list_active_allocations() == []
    assert manager.list_available_ips() == [
        "192.168.10.100",
        "192.168.10.101",
        "192.168.10.102",
    ]

    history = manager.get_allocation_history(device_ids[0])
    assert history == [released]

    conn = get_connection(db_path)
    try:
        events = get_events_by_device(conn, device_ids[0])
        assert [row["event_type"] for row in events] == ["IP_ALLOCATED", "IP_RELEASED"]
    finally:
        close_connection(conn)


def test_reallocation_after_release_reuses_ip_and_creates_new_record(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """Released IPs are reused via lowest-available policy with a new allocation_id."""
    _, _, manager, device_ids = temp_ipam_env

    first = manager.allocate_ip(device_ids[0])
    second = manager.allocate_ip(device_ids[1])
    assert first.ip_address == "192.168.10.100"
    assert second.ip_address == "192.168.10.101"

    released_first = manager.release_ip(device_ids[0])
    reallocated_third = manager.allocate_ip(device_ids[2])
    reallocated_first = manager.allocate_ip(device_ids[0])

    assert reallocated_third.ip_address == "192.168.10.100"
    assert reallocated_third.allocation_id != first.allocation_id
    assert reallocated_first.ip_address == "192.168.10.102"

    dev0_history = manager.get_allocation_history(device_ids[0])
    assert dev0_history == [released_first, reallocated_first]
    assert len(manager.list_active_allocations()) == 3


def test_unknown_device_raises_device_not_found(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """Operations on unknown device_id raise DeviceNotFoundError."""
    _, _, manager, _ = temp_ipam_env

    with pytest.raises(DeviceNotFoundError):
        manager.allocate_ip(99999)
    with pytest.raises(DeviceNotFoundError):
        manager.release_ip(99999)
    with pytest.raises(DeviceNotFoundError):
        manager.get_active_ip(99999)
    with pytest.raises(DeviceNotFoundError):
        manager.get_allocation_history(99999)


def test_duplicate_allocation_for_same_device_raises_error(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """Allocating again for a device with an active IP raises DeviceAlreadyAllocatedError."""
    db_path, _, manager, device_ids = temp_ipam_env
    first = manager.allocate_ip(device_ids[0])

    with pytest.raises(DeviceAlreadyAllocatedError):
        manager.allocate_ip(device_ids[0])

    assert manager.get_active_ip(device_ids[0]) == first
    conn = get_connection(db_path)
    try:
        assert len(get_events_by_device(conn, device_ids[0])) == 1
    finally:
        close_connection(conn)


def test_release_unallocated_device_raises_no_active_allocation(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
) -> None:
    """Releasing a registered device without an active IP raises NoActiveAllocationError."""
    _, _, manager, device_ids = temp_ipam_env

    with pytest.raises(NoActiveAllocationError):
        manager.release_ip(device_ids[0])


def test_pool_exhaustion_raises_ip_pool_exhausted(tmp_path: Path) -> None:
    """Pool exhaustion raises IPPoolExhaustedError and writes no orphan records."""
    db_path = tmp_path / "test_exhausted.db"
    initialize_database(db_path)
    device_ids = _register_devices(db_path, 3)
    pool = IPPool(
        "192.168.10.0/24",
        start_ip="192.168.10.100",
        end_ip="192.168.10.101",
    )
    manager = IPManager(ip_pool=pool, db_path=db_path)

    manager.allocate_ip(device_ids[0])
    manager.allocate_ip(device_ids[1])

    with pytest.raises(IPPoolExhaustedError):
        manager.allocate_ip(device_ids[2])

    assert manager.get_active_ip(device_ids[2]) is None
    assert manager.list_available_ips() == []


def test_transaction_rolls_back_when_event_logging_fails(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failure during event logging rolls back both allocation and release updates."""
    _, _, manager, device_ids = temp_ipam_env

    def _failing_event_log(*args: object, **kwargs: object) -> int:
        raise sqlite3.OperationalError("simulated event_logs write failure")

    # Failure during allocate_ip leaves no active allocation.
    monkeypatch.setattr("controller.ip_manager.create_event_log", _failing_event_log)
    with pytest.raises(IPAMDatabaseError):
        manager.allocate_ip(device_ids[0])
    assert manager.get_active_ip(device_ids[0]) is None
    assert manager.get_allocation_history(device_ids[0]) == []

    # Restore event logging to allocate, then fail during release_ip.
    monkeypatch.undo()
    allocated = manager.allocate_ip(device_ids[0])

    monkeypatch.setattr("controller.ip_manager.create_event_log", _failing_event_log)
    with pytest.raises(IPAMDatabaseError):
        manager.release_ip(device_ids[0])

    still_active = manager.get_active_ip(device_ids[0])
    assert still_active == allocated


def test_connection_factory_injection_supports_custom_db(tmp_path: Path) -> None:
    """IPManager can use an injected connection_factory for isolated testing."""
    db_path = tmp_path / "factory_test.db"
    initialize_database(db_path)
    device_ids = _register_devices(db_path, 1)
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.50", end_ip="192.168.10.55")

    manager = IPManager(
        ip_pool=pool,
        connection_factory=lambda: get_connection(db_path, isolation_level=None),
    )
    allocated = manager.allocate_ip(device_ids[0])
    assert allocated.ip_address == "192.168.10.50"


def test_constructor_rejects_both_db_path_and_connection_factory(tmp_path: Path) -> None:
    """Providing both db_path and connection_factory raises ValueError."""
    pool = IPPool("192.168.10.0/24")
    with pytest.raises(ValueError):
        IPManager(
            ip_pool=pool,
            db_path=tmp_path / "a.db",
            connection_factory=lambda: get_connection(tmp_path / "a.db"),
        )


def test_integrity_error_mapping_distinguishes_unique_and_fk_errors(
    temp_ipam_env: tuple[Path, IPPool, IPManager, list[int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only active ip_allocations UNIQUE violations become DuplicateAllocationError."""
    _, _, manager, device_ids = temp_ipam_env

    def _raise_ip_unique(*args: object, **kwargs: object) -> int:
        raise sqlite3.IntegrityError(
            "UNIQUE constraint failed: ip_allocations.ip_address"
        )

    def _raise_device_unique(*args: object, **kwargs: object) -> int:
        raise sqlite3.IntegrityError(
            "UNIQUE constraint failed: ip_allocations.device_id"
        )

    def _raise_fk_error(*args: object, **kwargs: object) -> int:
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")

    monkeypatch.setattr("controller.ip_manager.create_ip_allocation", _raise_ip_unique)
    with pytest.raises(DuplicateAllocationError) as ip_exc:
        manager.allocate_ip(device_ids[0])
    assert not isinstance(ip_exc.value, DeviceAlreadyAllocatedError)

    monkeypatch.setattr("controller.ip_manager.create_ip_allocation", _raise_device_unique)
    with pytest.raises(DeviceAlreadyAllocatedError):
        manager.allocate_ip(device_ids[0])

    monkeypatch.setattr("controller.ip_manager.create_ip_allocation", _raise_fk_error)
    with pytest.raises(IPAMDatabaseError) as fk_exc:
        manager.allocate_ip(device_ids[0])
    assert not isinstance(fk_exc.value, DuplicateAllocationError)


def test_concurrent_allocations_assign_unique_ips_and_exhaust_cleanly(
    tmp_path: Path,
) -> None:
    """Concurrent allocate_ip calls serialize safely with zero duplicate active IPs."""
    db_path = tmp_path / "test_concurrent.db"
    initialize_database(db_path)
    device_ids = _register_devices(db_path, 6)
    pool = IPPool(
        "192.168.10.0/24",
        start_ip="192.168.10.100",
        end_ip="192.168.10.103",
    )
    manager = IPManager(ip_pool=pool, db_path=db_path, timeout=15.0)
    barrier = threading.Barrier(len(device_ids))

    def _worker(dev_id: int) -> IPAllocationResult | Exception:
        barrier.wait()
        try:
            return manager.allocate_ip(dev_id)
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(max_workers=len(device_ids)) as executor:
        outcomes = list(executor.map(_worker, device_ids))

    successes = [o for o in outcomes if isinstance(o, IPAllocationResult)]
    failures = [o for o in outcomes if isinstance(o, Exception)]

    assert len(successes) == 4
    assert len(failures) == 2
    assert all(isinstance(exc, IPPoolExhaustedError) for exc in failures)
    assert {res.ip_address for res in successes} == {
        "192.168.10.100",
        "192.168.10.101",
        "192.168.10.102",
        "192.168.10.103",
    }
    assert len(manager.list_active_allocations()) == 4


def test_concurrent_duplicate_allocations_for_same_device(tmp_path: Path) -> None:
    """Concurrent allocate_ip calls for the same device allow exactly one winner."""
    db_path = tmp_path / "test_concurrent_same_device.db"
    initialize_database(db_path)
    device_id = _register_devices(db_path, 1)[0]
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.100", end_ip="192.168.10.110")
    manager = IPManager(ip_pool=pool, db_path=db_path, timeout=15.0)
    workers = 4
    barrier = threading.Barrier(workers)

    def _worker(_: int) -> IPAllocationResult | Exception:
        barrier.wait()
        try:
            return manager.allocate_ip(device_id)
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as executor:
        outcomes = list(executor.map(_worker, range(workers)))

    successes = [o for o in outcomes if isinstance(o, IPAllocationResult)]
    failures = [o for o in outcomes if isinstance(o, Exception)]

    assert len(successes) == 1
    assert len(failures) == workers - 1
    assert all(isinstance(exc, DeviceAlreadyAllocatedError) for exc in failures)
    assert len(manager.get_allocation_history(device_id)) == 1
