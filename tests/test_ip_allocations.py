"""Tests for IP allocation record database operations."""

import sqlite3

import pytest

from database.devices import create_device
from database.ip_allocations import (
    create_ip_allocation,
    get_ip_allocation_by_device,
    get_ip_allocation_by_ip,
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
