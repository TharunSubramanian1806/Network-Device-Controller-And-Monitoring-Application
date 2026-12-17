"""Tests for device CRUD operations and transaction boundaries."""

import sqlite3

import pytest

from database.configurations import create_configuration, get_configuration_by_device
from database.device_status import get_device_status, insert_device_status
from database.devices import (
    create_device,
    delete_device,
    get_device_by_id,
    get_device_by_name,
    list_devices,
    update_device,
)
from database.event_logs import create_event_log, get_event_log_by_id
from database.status_history import create_status_history, get_status_history_by_device


def test_insert_and_retrieve_device(db_connection: sqlite3.Connection) -> None:
    """Insert a device and retrieve it by ID and name."""
    device_id = create_device(
        db_connection,
        device_name="ap-floor1",
        container_id="ap_container_01",
    )
    db_connection.commit()

    by_id = get_device_by_id(db_connection, device_id)
    by_name = get_device_by_name(db_connection, "ap-floor1")

    assert by_id is not None
    assert by_name is not None
    assert by_id["device_id"] == device_id
    assert by_id["device_name"] == "ap-floor1"
    assert by_id["container_id"] == "ap_container_01"
    assert by_id["created_at"] is not None
    assert len(list_devices(db_connection)) == 1


def test_update_device_information(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Update device name and container ID."""
    updated = update_device(
        db_connection,
        device_id=sample_device_id,
        device_name="ap-floor2",
        container_id="ap_container_02",
    )
    db_connection.commit()

    assert updated is True
    record = get_device_by_id(db_connection, sample_device_id)
    assert record is not None
    assert record["device_name"] == "ap-floor2"
    assert record["container_id"] == "ap_container_02"


def test_delete_device_and_cascade_or_set_null(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Deleting a device cascades child rows and sets event_logs.device_id to NULL."""
    create_status_history(
        db_connection,
        sample_device_id,
        previous_status=None,
        new_status="ONLINE",
        reason="Initial",
    )
    create_configuration(db_connection, sample_device_id, ssid="CorpWiFi", channel=36)
    insert_device_status(db_connection, sample_device_id, status="ONLINE")
    event_id = create_event_log(
        db_connection,
        event_type="DEVICE_REGISTERED",
        message="Device registered",
        device_id=sample_device_id,
    )
    db_connection.commit()

    deleted = delete_device(db_connection, sample_device_id)
    db_connection.commit()

    assert deleted is True
    assert get_device_by_id(db_connection, sample_device_id) is None
    assert get_status_history_by_device(db_connection, sample_device_id) == []
    assert get_configuration_by_device(db_connection, sample_device_id) is None
    assert get_device_status(db_connection, sample_device_id) is None

    preserved_event = get_event_log_by_id(db_connection, event_id)
    assert preserved_event is not None
    assert preserved_event["device_id"] is None


def test_reject_duplicate_device_names(db_connection: sqlite3.Connection) -> None:
    """Duplicate device_name values are rejected by UNIQUE constraint."""
    create_device(db_connection, device_name="ap-dup", container_id="cid-a")
    db_connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        create_device(db_connection, device_name="ap-dup", container_id="cid-b")
    db_connection.rollback()


def test_caller_controls_transaction_rollback(
    db_connection: sqlite3.Connection,
) -> None:
    """CRUD operations do not auto-commit so caller rollback discards changes."""
    device_id = create_device(
        db_connection,
        device_name="ap-uncommitted",
        container_id="cid-temp",
    )
    db_connection.rollback()

    assert get_device_by_id(db_connection, device_id) is None
