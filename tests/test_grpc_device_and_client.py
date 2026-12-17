"""Integration tests for DeviceGrpcServer and ControllerGrpcClient RPCs."""

from pathlib import Path
import time

import pytest

from controller.exceptions import ConfigurationDeliveryError, DeviceUnreachableError
from controller.grpc_client import ControllerGrpcClient, RemoteDeviceConfig
from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore


@pytest.fixture
def running_device_server(tmp_path: Path):
    """Start a real DeviceGrpcServer backed by an isolated device SQLite DB."""
    store = DeviceStore(db_path=tmp_path / "device.db")
    store.initialize(
        device_uid="ap-01",
        device_name="ap-1",
        management_ip="127.0.0.1",
        device_type="WiFi6-AP",
        mac_address="AA:BB:CC:DD:EE:01",
        location="Floor-1",
    )
    server = DeviceGrpcServer(store=store, host="127.0.0.1", port=0)
    port = server.start()
    try:
        yield store, server, port
    finally:
        server.stop(grace=1.0)


def test_all_four_grpc_rpcs_work_end_to_end(running_device_server) -> None:
    """GetDeviceInfo, ApplyConfiguration, GetConfiguration, and Echo work over gRPC."""
    store, _, port = running_device_server
    client = ControllerGrpcClient(default_timeout_seconds=3.0)

    info = client.get_device_info("127.0.0.1", port)
    assert info.device_uid == "ap-01"
    assert info.device_name == "ap-1"
    assert info.mac_address == "AA:BB:CC:DD:EE:01"
    assert info.config_version == 0

    echo = client.echo("127.0.0.1", port, sequence=1)
    assert echo.alive is True
    assert echo.device_uid == "ap-01"
    assert echo.config_version == 0

    ack = client.apply_configuration(
        management_ip="127.0.0.1",
        grpc_port=port,
        desired_version=1,
        config=RemoteDeviceConfig(
            device_name="ap-1-updated",
            mac_address="AA:BB:CC:DD:EE:99",
            ssid="Corp-WiFi",
            vlan_id=100,
            location="Floor-2",
            device_type="WiFi6E-AP",
        ),
    )
    assert ack.success is True
    assert ack.applied_version == 1

    remote_cfg = client.get_configuration("127.0.0.1", port)
    assert remote_cfg.config_version == 1
    assert remote_cfg.config.ssid == "Corp-WiFi"
    assert remote_cfg.config.vlan_id == 100
    assert remote_cfg.config.device_name == "ap-1-updated"
    assert store.get_configuration().ssid == "Corp-WiFi"


def test_invalid_apply_configuration_and_unreachable_device(
    running_device_server,
) -> None:
    """Invalid payloads raise ConfigurationDeliveryError; closed ports raise unreachable."""
    store, server, port = running_device_server
    client = ControllerGrpcClient(default_timeout_seconds=1.0)

    with pytest.raises(ConfigurationDeliveryError):
        client.apply_configuration(
            management_ip="127.0.0.1",
            grpc_port=port,
            desired_version=1,
            config=RemoteDeviceConfig(
                device_name="ap-1",
                mac_address="INVALID-MAC",
                ssid="Corp",
                vlan_id=100,
                location=None,
                device_type="WLAN-AP",
            ),
        )
    assert store.get_configuration().config_version == 0

    server.stop(grace=0.5)
    with pytest.raises(DeviceUnreachableError):
        client.echo("127.0.0.1", port, timeout=0.5)


def test_grpc_timeout_raises_device_unreachable(tmp_path: Path, monkeypatch) -> None:
    """Slow RPC exceeding deadline raises DeviceUnreachableError cleanly."""
    store = DeviceStore(db_path=tmp_path / "slow.db")
    store.initialize("ap-slow", "ap-slow", "127.0.0.1")

    def _slow_identity():
        time.sleep(0.4)
        return store._get_orig_identity()

    store._get_orig_identity = store.get_identity  # type: ignore[attr-defined]
    monkeypatch.setattr(store, "get_identity", _slow_identity)

    server = DeviceGrpcServer(store=store, host="127.0.0.1", port=0)
    port = server.start()
    try:
        client = ControllerGrpcClient(default_timeout_seconds=0.1)
        with pytest.raises(DeviceUnreachableError):
            client.echo("127.0.0.1", port, timeout=0.1)
    finally:
        server.stop(grace=0.5)
