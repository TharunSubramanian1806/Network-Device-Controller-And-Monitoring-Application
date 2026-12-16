"""Tests for IP allocation record database operations."""

import sqlite3

import pytest

from database.devices import create_device
from database.ip_allocations import (
    create_ip_allocation,
    get_active_allocation_by_device,
    get_active_allocation_by_ip,
    get_active_ip_addresses,
    get_allocation_history_by_device,
    get_allocation_history_by_ip,
    get_ip_allocation_by_device,
    get_ip_allocation_by_id,
    get_ip_allocation_by_ip,
    list_active_ip_allocations,
    release_allocation_by_id,
    update_ip_allocation_status,
)


def test_insert_and_retrieve_ip_allocation(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Insert an IP allocation record and retrieve it by device and IP."""
    allocation_id = create_ip_allocation(
        db_connection,
        device_id=sample_device_id,
        ip_address="172.20.0.11",
        allocation_status="ALLOCATED",
    )
    db_connection.commit()

    by_device = get_ip_allocation_by_device(db_connection, sample_device_id)
    by_ip = get_ip_allocation_by_ip(db_connection, "172.20.0.11")

    assert by_device is not None
    assert by_ip is not None
    assert by_device["allocation_id"] == allocation_id
    assert by_device["allocation_status"] == "ALLOCATED"

    updated = update_ip_allocation_status(db_connection, sample_device_id, "RELEASED")
    db_connection.commit()
    assert updated is True
    assert get_ip_allocation_by_device(db_connection, sample_device_id)["allocation_status"] == "RELEASED"


def test_reject_duplicate_ip_addresses(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Duplicate IP addresses across devices are rejected."""
    second_device_id = create_device(db_connection, "ap-test-02", "container-test-02")
    create_ip_allocation(db_connection, sample_device_id, "172.20.0.20", "ALLOCATED")
    db_connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        create_ip_allocation(db_connection, second_device_id, "172.20.0.20", "ALLOCATED")
    db_connection.rollback()


def test_reject_invalid_allocation_status(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Invalid allocation_status values fail the CHECK constraint."""
    with pytest.raises(sqlite3.IntegrityError):
        create_ip_allocation(
            db_connection,
            device_id=sample_device_id,
            ip_address="172.20.0.21",
            allocation_status="PENDING",
        )
    db_connection.rollback()


def test_enforce_device_foreign_key_on_ip_allocations(
    db_connection: sqlite3.Connection,
) -> None:
    """Inserting an IP allocation for a non-existent device_id fails."""
    with pytest.raises(sqlite3.IntegrityError):
        create_ip_allocation(
            db_connection,
            device_id=99999,
            ip_address="172.20.0.22",
            allocation_status="ALLOCATED",
        )
    db_connection.rollback()


def test_release_allocation_by_id_sets_timestamp_and_frees_active_slots(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Releasing by ID marks RELEASED, sets released_at, and is idempotent-safe."""
    allocation_id = create_ip_allocation(
        db_connection,
        device_id=sample_device_id,
        ip_address="192.168.10.100",
        allocation_status="ALLOCATED",
    )
    db_connection.commit()

    assert release_allocation_by_id(db_connection, allocation_id) is True
    db_connection.commit()

    released_row = get_ip_allocation_by_id(db_connection, allocation_id)
    assert released_row is not None
    assert released_row["allocation_status"] == "RELEASED"
    assert released_row["released_at"] is not None
    assert get_active_allocation_by_device(db_connection, sample_device_id) is None
    assert get_active_allocation_by_ip(db_connection, "192.168.10.100") is None
    assert release_allocation_by_id(db_connection, allocation_id) is False


def test_multiple_historical_allocations_and_ip_reuse(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """History queries retain RELEASED rows alongside newly allocated rows."""
    second_device_id = create_device(db_connection, "ap-test-02", "container-test-02")

    first_id = create_ip_allocation(db_connection, sample_device_id, "192.168.10.100")
    release_allocation_by_id(db_connection, first_id)

    reused_id = create_ip_allocation(db_connection, second_device_id, "192.168.10.100")
    new_device1_id = create_ip_allocation(db_connection, sample_device_id, "192.168.10.101")
    db_connection.commit()

    assert reused_id != first_id
    assert new_device1_id != first_id

    device1_history = get_allocation_history_by_device(db_connection, sample_device_id)
    assert [row["allocation_id"] for row in device1_history] == [first_id, new_device1_id]
    assert [row["allocation_status"] for row in device1_history] == ["RELEASED", "ALLOCATED"]

    ip_history = get_allocation_history_by_ip(db_connection, "192.168.10.100")
    assert [row["allocation_id"] for row in ip_history] == [first_id, reused_id]
    assert [row["device_id"] for row in ip_history] == [sample_device_id, second_device_id]

    assert get_active_ip_addresses(db_connection) == ["192.168.10.100", "192.168.10.101"]
    assert len(list_active_ip_allocations(db_connection)) == 2


def test_reject_duplicate_active_allocation_for_same_device(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Partial unique index prevents two simultaneous ALLOCATED rows per device."""
    create_ip_allocation(db_connection, sample_device_id, "192.168.10.100")
    db_connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        create_ip_allocation(db_connection, sample_device_id, "192.168.10.101")
    db_connection.rollback()


def test_crud_functions_do_not_autocommit(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Caller rollback reverts create_ip_allocation and release_allocation_by_id."""
    alloc_id = create_ip_allocation(db_connection, sample_device_id, "192.168.10.105")
    db_connection.commit()

    assert release_allocation_by_id(db_connection, alloc_id) is True
    db_connection.rollback()

    active = get_active_allocation_by_device(db_connection, sample_device_id)
    assert active is not None
    assert active["allocation_id"] == alloc_id
    assert active["allocation_status"] == "ALLOCATED"
