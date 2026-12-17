"""Tests for ConfigurationService push, sync persistence, and resynchronization."""

from pathlib import Path

import pytest

from controller.config import ControllerSettings
from controller.config_service import ConfigurationService
from controller.device_service import DeviceService
from controller.exceptions import (
    ConfigurationValidationError,
    DeviceUnreachableError,
    ImmutableFieldError,
)
from controller.grpc_client import ControllerGrpcClient
from database.init_db import initialize_database
from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore


@pytest.fixture
def config_sync_env(tmp_path: Path):
    """Set up controller DB, services, and a real gRPC device server."""
    ctrl_db = tmp_path / "ctrl.db"
    dev_db = tmp_path / "ap1.db"
    initialize_database(ctrl_db)

    dev_store = DeviceStore(dev_db)
    dev_store.initialize("ap-01", "ap-1", "127.0.0.1", mac_address="AA:BB:CC:DD:EE:01")
    dev_server = DeviceGrpcServer(dev_store, host="127.0.0.1", port=0)
    port = dev_server.start()

    settings = ControllerSettings(db_path=ctrl_db, grpc_timeout_seconds=1.5)
    client = ControllerGrpcClient(default_timeout_seconds=1.5)
    device_service = DeviceService(settings, client, db_path=ctrl_db)
    config_service = ConfigurationService(settings, client, db_path=ctrl_db)
    device = device_service.onboard_device("127.0.0.1", grpc_port=port)

    try:
        yield ctrl_db, dev_db, settings, client, config_service, dev_store, dev_server, port, device.device_id
    finally:
        dev_server.stop(grace=0.5)


def test_update_all_fields_syncs_and_matches_device_version(config_sync_env) -> None:
    """Successful configuration update persists desired & applied versions as SYNCED."""
    _, _, _, _, config_service, dev_store, _, _, device_id = config_sync_env

    result = config_service.update_configuration(
        device_id=device_id,
        device_name="ap-1-floor2",
        mac_address="AA:BB:CC:DD:EE:77",
        ssid="Corp-Secure",
        vlan_id=200,
        location="Floor-2-East",
        device_type="WiFi6E-AP",
    )

    assert result.sync_status == "SYNCED"
    assert result.desired_version == 1
    assert result.applied_version == 1
    assert result.live_config_version == 1
    assert dev_store.get_configuration().ssid == "Corp-Secure"
    assert dev_store.get_configuration().vlan_id == 200
    assert dev_store.get_configuration().config_version == 1


def test_failed_push_retains_desired_config_and_resyncs_across_restart(
    config_sync_env,
) -> None:
    """Unreachable push retains desired config; new ConfigurationService resyncs it."""
    ctrl_db, dev_db, settings, client, config_service, _, dev_server, port, device_id = (
        config_sync_env
    )

    # Stop device to simulate unreachable AP
    dev_server.stop(grace=0.5)

    with pytest.raises(DeviceUnreachableError) as exc_info:
        config_service.update_configuration(
            device_id=device_id,
            device_name="ap-1",
            mac_address="AA:BB:CC:DD:EE:01",
            ssid="Resync-SSID",
            vlan_id=300,
            location="Server-Room",
            device_type="WLAN-AP",
        )
    assert exc_info.value.saved_configuration is not None

    # Simulate controller restart: fresh ConfigurationService reads persisted DB state.
    restarted_cfg_svc = ConfigurationService(settings, client, db_path=ctrl_db)
    stored = restarted_cfg_svc.get_configuration(device_id, fetch_live=True)
    assert stored.ssid == "Resync-SSID"
    assert stored.vlan_id == 300
    assert stored.desired_version == 1
    assert stored.applied_version == 0
    assert stored.sync_status == "DEVICE_UNREACHABLE"
    assert stored.live_reachable is False

    # Bring device back online on same port
    new_store = DeviceStore(dev_db)
    restarted_dev_server = DeviceGrpcServer(new_store, host="127.0.0.1", port=port)
    restarted_dev_server.start()
    try:
        synced = restarted_cfg_svc.resync_device(device_id)
        assert synced is not None
        assert synced.sync_status == "SYNCED"
        assert synced.applied_version == 1
        assert new_store.get_configuration().ssid == "Resync-SSID"
        assert new_store.get_configuration().config_version == 1
    finally:
        restarted_dev_server.stop(grace=0.5)


def test_config_rejects_immutable_ip_and_invalid_fields(config_sync_env) -> None:
    """Attempting to edit management_ip or pass invalid VLAN raises errors."""
    _, _, _, _, config_service, _, _, _, device_id = config_sync_env

    with pytest.raises(ImmutableFieldError):
        config_service.update_configuration(
            device_id=device_id,
            ssid="Corp",
            management_ip="172.28.0.99",
        )

    with pytest.raises(ConfigurationValidationError):
        config_service.update_configuration(
            device_id=device_id,
            ssid="Corp",
            vlan_id=9999,
        )
