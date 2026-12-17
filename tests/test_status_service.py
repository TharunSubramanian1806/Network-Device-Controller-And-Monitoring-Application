"""Tests for Echo health monitoring, failure threshold, history, and resync."""

import asyncio
from pathlib import Path

import pytest

from controller.config import ControllerSettings
from controller.config_service import ConfigurationService
from controller.device_service import DeviceService
from controller.exceptions import DeviceUnreachableError
from controller.grpc_client import ControllerGrpcClient
from controller.status_service import AsyncHealthMonitor, StatusService
from database.init_db import initialize_database
from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore


@pytest.fixture
def health_env(tmp_path: Path):
    """Set up controller DB, services, and a real device gRPC server."""
    ctrl_db = tmp_path / "ctrl_health.db"
    dev_db = tmp_path / "ap_health.db"
    initialize_database(ctrl_db)

    dev_store = DeviceStore(dev_db)
    dev_store.initialize("ap-01", "ap-1", "127.0.0.1")
    dev_server = DeviceGrpcServer(dev_store, host="127.0.0.1", port=0)
    port = dev_server.start()

    settings = ControllerSettings(
        db_path=ctrl_db,
        grpc_timeout_seconds=0.5,
        echo_timeout_seconds=0.5,
        offline_failure_threshold=2,
    )
    client = ControllerGrpcClient(default_timeout_seconds=0.5)
    dev_svc = DeviceService(settings, client, db_path=ctrl_db)
    cfg_svc = ConfigurationService(settings, client, db_path=ctrl_db)
    status_svc = StatusService(
        grpc_client=client,
        config_service=cfg_svc,
        db_path=ctrl_db,
        echo_timeout_seconds=0.5,
        offline_failure_threshold=2,
    )
    device = dev_svc.onboard_device("127.0.0.1", grpc_port=port)
    try:
        yield dev_db, dev_store, dev_server, port, cfg_svc, status_svc, device.device_id
    finally:
        dev_server.stop(grace=0.5)


def test_two_consecutive_failures_mark_offline_and_recovery_resyncs(
    health_env,
) -> None:
    """1st Echo failure retains ONLINE; 2nd marks OFFLINE; recovery auto-resyncs."""
    dev_db, _, dev_server, port, cfg_svc, status_svc, device_id = health_env

    # Healthy Echo keeps ONLINE without duplicate history entries.
    r1 = status_svc.check_device_health(device_id)
    assert r1.status == "ONLINE"
    assert r1.consecutive_failures == 0
    _, total_after_ok = status_svc.get_status_history(device_id)
    assert total_after_ok == 1

    # Stop device, push config so it becomes DEVICE_UNREACHABLE.
    dev_server.stop(grace=0.5)
    with pytest.raises(DeviceUnreachableError):
        cfg_svc.update_configuration(device_id, ssid="Recovered-WLAN", vlan_id=50)

    # 1st failed Echo: retains ONLINE, consecutive_failures == 1
    fail1 = status_svc.check_device_health(device_id)
    assert fail1.status == "ONLINE"
    assert fail1.consecutive_failures == 1
    _, total_after_fail1 = status_svc.get_status_history(device_id)
    assert total_after_fail1 == 1

    # 2nd failed Echo: transitions to OFFLINE, records history
    fail2 = status_svc.check_device_health(device_id)
    assert fail2.status == "OFFLINE"
    assert fail2.consecutive_failures == 2
    history, total_after_fail2 = status_svc.get_status_history(device_id)
    assert total_after_fail2 == 2
    assert history[0].previous_status == "ONLINE"
    assert history[0].new_status == "OFFLINE"

    # Restart device: next Echo marks ONLINE and auto-resyncs config
    restarted_store = DeviceStore(dev_db)
    restarted_server = DeviceGrpcServer(restarted_store, host="127.0.0.1", port=port)
    restarted_server.start()
    try:
        recovered = status_svc.check_device_health(device_id)
        assert recovered.status == "ONLINE"
        assert recovered.consecutive_failures == 0

        synced_cfg = cfg_svc.get_configuration(device_id, fetch_live=False)
        assert synced_cfg.sync_status == "SYNCED"
        assert restarted_store.get_configuration().ssid == "Recovered-WLAN"
    finally:
        restarted_server.stop(grace=0.5)


def test_async_health_monitor_runs_concurrently_and_stops_cleanly(
    tmp_path: Path,
) -> None:
    """AsyncHealthMonitor checks multiple devices concurrently and stops cleanly."""
    ctrl_db = tmp_path / "ctrl_async.db"
    initialize_database(ctrl_db)

    s1 = DeviceStore(tmp_path / "d1.db")
    s1.initialize("ap-01", "ap-1", "127.0.0.1")
    srv1 = DeviceGrpcServer(s1, host="127.0.0.1", port=0)
    p1 = srv1.start()

    s2 = DeviceStore(tmp_path / "d2.db")
    s2.initialize("ap-02", "ap-2", "127.0.0.1")
    srv2 = DeviceGrpcServer(s2, host="127.0.0.1", port=0)
    p2 = srv2.start()

    settings = ControllerSettings(db_path=ctrl_db, echo_timeout_seconds=0.3)
    client = ControllerGrpcClient(default_timeout_seconds=0.3)
    dev_svc = DeviceService(settings, client, db_path=ctrl_db)
    cfg_svc = ConfigurationService(settings, client, db_path=ctrl_db)
    status_svc = StatusService(
        client,
        cfg_svc,
        db_path=ctrl_db,
        echo_timeout_seconds=0.3,
        offline_failure_threshold=2,
    )

    d1 = dev_svc.onboard_device("127.0.0.1", grpc_port=p1)
    d2 = dev_svc.onboard_device("localhost", grpc_port=p2)
    srv2.stop(grace=0.5)  # d2 unreachable while d1 stays healthy

    async def _run() -> None:
        monitor = AsyncHealthMonitor(status_svc, check_interval_seconds=0.05)
        await monitor.start()
        assert monitor.is_running is True
        await asyncio.sleep(0.25)
        await monitor.stop()
        assert monitor.is_running is False

    try:
        asyncio.run(_run())
        assert status_svc.get_status(d1.device_id).status == "ONLINE"
        assert status_svc.get_status(d2.device_id).status == "OFFLINE"
    finally:
        srv1.stop(grace=0.5)
