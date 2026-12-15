"""Shared pytest fixtures for temporary SQLite database testing."""

import sqlite3
from pathlib import Path

import pytest

from database.db import close_connection, get_connection
from database.devices import create_device
from database.init_db import initialize_database


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Return an isolated temporary SQLite file path for a single test."""
    return tmp_path / "test_wireless_controller.db"


@pytest.fixture
def db_connection(temp_db_path: Path) -> sqlite3.Connection:
    """Provide an initialized temporary SQLite connection and close it after test."""
    initialize_database(temp_db_path)
    connection = get_connection(temp_db_path)
    try:
        yield connection
    finally:
        close_connection(connection)


@pytest.fixture
def sample_device_id(db_connection: sqlite3.Connection) -> int:
    """Create and commit a sample device for tests requiring an existing device."""
    device_id = create_device(
        db_connection,
        device_name="ap-test-01",
        container_id="container-test-01",
    )
    db_connection.commit()
    return device_id
