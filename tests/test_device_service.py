"""Tests for controller DeviceService onboarding, duplicates, and immutability."""

from pathlib import Path
import socket

import pytest

from controller.config import ControllerSettings
from controller.device_service import DeviceService
from controller.exceptions import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceUnreachableError,
    ImmutableFieldError,
    InvalidDeviceResponseError,
)
from controller.grpc_client import ControllerGrpcClient, RemoteDeviceInfo
from database.db import close_connection, get_connection
from database.devices import list_devices
from database.event_logs import query_events
from database.init_db import initialize_database
from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def onboarding_env(tmp_path: Path):
    """Provide isolated controller DB, DeviceService, and two real gRPC devices."""
    ctrl_db = tmp_path / "controller.db"
    initialize_database(ctrl_db)

    store1 = DeviceStore(tmp_path / "ap1.db")
    store1.initialize("ap-01", "ap-1", "127.0.0.1", mac_address="AA:BB:CC:DD:EE:01")
    srv1 = DeviceGrpcServer(store1, host="127.0.0.1", port=0)
    port1 = srv1.start()

    store2 = DeviceStore(tmp_path / "ap2.db")
    # Same DEVICE_ID on a second server/port to test duplicate DEVICE_ID rejection.
    store2.initialize("ap-01", "ap-dup-uid", "127.0.0.2")
    srv2 = DeviceGrpcServer(store2, host="127.0.0.1", port=0)
    port2 = srv2.start()

    settings = ControllerSettings(db_path=ctrl_db, grpc_timeout_seconds=1.0)
    client = ControllerGrpcClient(default_timeout_seconds=1.0)
    service = DeviceService(settings=settings, grpc_client=client, db_path=ctrl_db)
    try:
        yield ctrl_db, service, port1, port2
    finally:
        srv1.stop(grace=0.5)
        srv2.stop(grace=0.5)


def test_successful_onboarding_and_duplicate_ip_or_uid_rejection(onboarding_env) -> None:
    """Onboarding populates device, status, sync_status; duplicates raise 409 error."""
    _, service, port1, port2 = onboarding_env

    onboarded = service.onboard_device("127.0.0.1", grpc_port=port1)
    assert onboarded.device_uid == "ap-01"
    assert onboarded.device_name == "ap-1"
    assert onboarded.management_ip == "127.0.0.1"
    assert onboarded.status == "ONLINE"
    assert onboarded.sync_status == "SYNCED"

    # Duplicate management IP rejected
    with pytest.raises(DeviceAlreadyExistsError):
        service.onboard_device("127.0.0.1", grpc_port=port1)

    # Duplicate DEVICE_ID on another IP/port rejected
    with pytest.raises(DeviceAlreadyExistsError):
        service.onboard_device("localhost", grpc_port=port2)


def test_unreachable_and_invalid_device_leave_no_database_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failed onboarding leaves zero rows in controller devices table."""
    ctrl_db = tmp_path / "ctrl_fail.db"
    initialize_database(ctrl_db)
    settings = ControllerSettings(db_path=ctrl_db, grpc_timeout_seconds=0.3)
    client = ControllerGrpcClient(default_timeout_seconds=0.3)
    service = DeviceService(settings=settings, grpc_client=client, db_path=ctrl_db)

    dead_port = _free_port()
    with pytest.raises(DeviceUnreachableError):
        service.onboard_device("127.0.0.1", grpc_port=dead_port)

    monkeypatch.setattr(
        client,
        "get_device_info",
        lambda **_kw: RemoteDeviceInfo(
            device_uid="",
            device_name="ap-bad",
            mac_address=None,
            device_type="WLAN-AP",
            management_ip="127.0.0.1",
            location=None,
            config_version=0,
        ),
    )
    with pytest.raises(InvalidDeviceResponseError):
        service.onboard_device("127.0.0.1", grpc_port=dead_port)

    conn = get_connection(ctrl_db)
    try:
        assert list_devices(conn) == []
    finally:
        close_connection(conn)


def test_update_device_editable_fields_and_immutable_ip_and_delete(
    onboarding_env,
) -> None:
    """Editable fields update cleanly; management_ip changes raise ImmutableFieldError."""
    ctrl_db, service, port1, _ = onboarding_env
    dev = service.onboard_device("127.0.0.1", grpc_port=port1)

    with pytest.raises(ImmutableFieldError):
        service.update_device(dev.device_id, management_ip="172.28.0.99")

    updated = service.update_device(
        dev.device_id,
        device_name="ap-lobby",
        location="Building-1",
    )
    assert updated.device_name == "ap-lobby"
    assert updated.location == "Building-1"
    assert updated.management_ip == "127.0.0.1"

    service.delete_device(dev.device_id)
    with pytest.raises(DeviceNotFoundError):
        service.get_device(dev.device_id)

    conn = get_connection(ctrl_db)
    try:
        event_types = [row["event_type"] for row in query_events(conn)]
        assert "DEVICE_ONBOARDED" in event_types
        assert "DEVICE_DELETED" in event_types
        assert "IP_ALLOCATED" not in event_types
        assert "IP_RELEASED" not in event_types
    finally:
        close_connection(conn)
