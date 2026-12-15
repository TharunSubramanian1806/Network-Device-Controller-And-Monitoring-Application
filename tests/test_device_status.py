"""Tests for device status database operations."""

import sqlite3

import pytest

from database.device_status import (
    get_device_status,
    insert_device_status,
    update_device_status,
)


def test_insert_device_status(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Insert an initial status record and retrieve it."""
    insert_device_status(
        db_connection,
        device_id=sample_device_id,
        status="UNKNOWN",
        last_heartbeat=None,
    )
    db_connection.commit()

    row = get_device_status(db_connection, sample_device_id)
    assert row is not None
    assert row["device_id"] == sample_device_id
    assert row["status"] == "UNKNOWN"
    assert row["last_heartbeat"] is None


def test_update_device_status(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Update status and last_heartbeat for a device."""
    insert_device_status(db_connection, sample_device_id, status="UNKNOWN")
    db_connection.commit()

    updated = update_device_status(
        db_connection,
        device_id=sample_device_id,
        status="ONLINE",
        last_heartbeat="2026-12-14 10:00:00",
    )
    db_connection.commit()

    assert updated is True
    row = get_device_status(db_connection, sample_device_id)
    assert row is not None
    assert row["status"] == "ONLINE"
    assert row["last_heartbeat"] == "2026-12-14 10:00:00"

    updated_offline = update_device_status(db_connection, sample_device_id, status="OFFLINE")
    db_connection.commit()
    assert updated_offline is True
    assert get_device_status(db_connection, sample_device_id)["status"] == "OFFLINE"


def test_reject_invalid_status_values(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Invalid status values are rejected by CHECK constraint."""
    with pytest.raises(sqlite3.IntegrityError):
        insert_device_status(db_connection, sample_device_id, status="REBOOTING")
    db_connection.rollback()
