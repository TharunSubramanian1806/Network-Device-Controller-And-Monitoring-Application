"""Tests for event log database operations."""

import sqlite3

from database.event_logs import (
    create_event_log,
    get_controller_events,
    get_event_log_by_id,
    get_events_by_device,
    list_events,
)


def test_insert_and_retrieve_event_log(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Insert an event log and retrieve it by ID and device."""
    event_id = create_event_log(
        db_connection,
        event_type="CONFIG_APPLIED",
        message="SSID updated",
        device_id=sample_device_id,
    )
    db_connection.commit()

    row = get_event_log_by_id(db_connection, event_id)
    assert row is not None
    assert row["device_id"] == sample_device_id
    assert row["event_type"] == "CONFIG_APPLIED"
    assert row["message"] == "SSID updated"


def test_multiple_events_for_one_device(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """A single device supports multiple sequential event history entries."""
    create_event_log(db_connection, "DEVICE_ONBOARDED", "Onboarded", sample_device_id)
    create_event_log(db_connection, "STATUS_CHANGE", "Marked ONLINE", sample_device_id)
    create_event_log(db_connection, "CONFIG_PUSH", "Channel set to 36", sample_device_id)
    db_connection.commit()

    history = get_events_by_device(db_connection, sample_device_id)
    assert len(history) == 3
    assert [row["event_type"] for row in history] == [
        "DEVICE_ONBOARDED",
        "STATUS_CHANGE",
        "CONFIG_PUSH",
    ]


def test_controller_wide_events_with_null_device_id(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Controller-wide events allow device_id = NULL and query separately."""
    create_event_log(db_connection, "CONTROLLER_START", "Controller initialized", None)
    create_event_log(db_connection, "DEVICE_PING", "Echo received", sample_device_id)
    db_connection.commit()

    controller_events = get_controller_events(db_connection)
    all_events = list_events(db_connection)

    assert len(controller_events) == 1
    assert controller_events[0]["device_id"] is None
    assert controller_events[0]["event_type"] == "CONTROLLER_START"
    assert len(all_events) == 2
