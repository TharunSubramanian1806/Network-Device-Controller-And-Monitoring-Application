"""Tests for device configuration database operations."""

import sqlite3

import pytest

from database.configurations import (
    create_configuration,
    get_configuration_by_device,
    update_configuration,
)


def test_insert_and_retrieve_configuration(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Insert a configuration record and retrieve it for the device."""
    config_id = create_configuration(
        db_connection,
        device_id=sample_device_id,
        ssid="OfficeNet",
        channel=6,
        tx_power_dbm=20.5,
        channel_width_mhz=40,
    )
    db_connection.commit()

    config = get_configuration_by_device(db_connection, sample_device_id)
    assert config is not None
    assert config["config_id"] == config_id
    assert config["ssid"] == "OfficeNet"
    assert config["channel"] == 6
    assert config["tx_power_dbm"] == 20.5
    assert config["channel_width_mhz"] == 40


def test_update_configuration(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Update configuration fields for an existing device configuration."""
    create_configuration(
        db_connection,
        device_id=sample_device_id,
        ssid="GuestNet",
        channel=1,
        tx_power_dbm=15.0,
        channel_width_mhz=20,
    )
    db_connection.commit()

    updated = update_configuration(
        db_connection,
        device_id=sample_device_id,
        ssid="GuestNet-5G",
        channel=149,
        tx_power_dbm=22.0,
        channel_width_mhz=80,
    )
    db_connection.commit()

    assert updated is True
    config = get_configuration_by_device(db_connection, sample_device_id)
    assert config is not None
    assert config["ssid"] == "GuestNet-5G"
    assert config["channel"] == 149
    assert config["tx_power_dbm"] == 22.0
    assert config["channel_width_mhz"] == 80


def test_enforce_one_configuration_per_device(
    db_connection: sqlite3.Connection,
    sample_device_id: int,
) -> None:
    """Inserting a second configuration for the same device_id is rejected."""
    create_configuration(db_connection, sample_device_id, ssid="Primary", channel=11)
    db_connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        create_configuration(db_connection, sample_device_id, ssid="Duplicate", channel=36)
    db_connection.rollback()
