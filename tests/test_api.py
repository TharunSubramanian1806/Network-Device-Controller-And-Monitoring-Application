"""Automated REST API tests for onboarding, config sync, monitoring, and errors."""

from pathlib import Path
import socket

from fastapi.testclient import TestClient
import pytest

from controller.api import create_app
from controller.config import ControllerSettings
from controller.exceptions import ControllerDatabaseError
from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def api_env(tmp_path: Path):
    """Create TestClient backed by temp controller DB and a real gRPC device."""
    ctrl_db = tmp_path / "api_ctrl.db"
    dev_db = tmp_path / "api_ap1.db"
    dev_store = DeviceStore(dev_db)
    dev_store.initialize(
        device_uid="ap-01",
        device_name="ap-1",
        management_ip="127.0.0.1",
        mac_address="AA:BB:CC:DD:EE:01",
        location="Floor-1",
        device_type="WiFi6-AP",
    )
    dev_server = DeviceGrpcServer(dev_store, host="127.0.0.1", port=0)
    dev_port = dev_server.start()

    settings = ControllerSettings(
        db_path=ctrl_db,
        grpc_timeout_seconds=1.0,
        echo_timeout_seconds=1.0,
        health_check_interval_seconds=60.0,
    )
    app = create_app(settings=settings, start_monitor=True)
    with TestClient(app) as client:
        try:
            yield client, app, dev_db, dev_store, dev_server, dev_port
        finally:
            dev_server.stop(grace=0.5)


def test_health_endpoints_and_cors(api_env) -> None:
    """GET /health succeeds, GET /healthz is removed, and CORS allows localhost:5173."""
    client, *_ = api_env
    res = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["health_monitor"] == "running"
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"

    assert client.get("/healthz").status_code == 404


def test_onboarding_device_crud_and_immutability(api_env) -> None:
    """Onboard via IP, reject duplicates, enforce immutable IP, and delete."""
    client, _, _, _, _, dev_port = api_env

    # Unreachable IP fails cleanly with 503 and does not insert row
    dead_res = client.post(
        "/api/devices",
        json={"management_ip": "127.0.0.1", "grpc_port": _free_port()},
    )
    assert dead_res.status_code == 503
    assert dead_res.json()["error"] == "DEVICE_UNREACHABLE"
    assert client.get("/api/devices").json()["total"] == 0

    # Successful onboarding
    res = client.post(
        "/api/devices",
        json={"management_ip": "127.0.0.1", "grpc_port": dev_port},
    )
    assert res.status_code == 201
    device = res.json()
    device_id = device["device_id"]
    assert device["device_uid"] == "ap-01"
    assert device["management_ip"] == "127.0.0.1"
    assert "ip_address" not in device
    assert "allocation_status" not in device
    assert device["sync_status"] == "SYNCED"

    # Duplicate IP -> 409
    dup = client.post(
        "/api/devices",
        json={"management_ip": "127.0.0.1", "grpc_port": dev_port},
    )
    assert dup.status_code == 409
    assert dup.json()["error"] == "DEVICE_ALREADY_EXISTS"

    # Update device metadata succeeds, but management_ip modification is rejected
    bad_put = client.put(
        f"/api/devices/{device_id}",
        json={"device_name": "ap-updated", "management_ip": "172.28.0.99"},
    )
    assert bad_put.status_code == 400
    assert bad_put.json()["error"] == "IMMUTABLE_FIELD"

    good_put = client.put(
        f"/api/devices/{device_id}",
        json={"device_name": "ap-lobby", "location": "Lobby"},
    )
    assert good_put.status_code == 200
    assert good_put.json()["device_name"] == "ap-lobby"
    assert good_put.json()["management_ip"] == "127.0.0.1"

    # Status, history, summary, and events
    assert client.get(f"/api/devices/{device_id}/status").status_code == 200
    hist = client.get(f"/api/devices/{device_id}/history")
    assert hist.status_code == 200
    assert hist.json()["total"] == 1

    summary = client.get("/api/summary")
    assert summary.status_code == 200
    assert summary.json()["total_devices"] == 1
    assert summary.json()["online"] == 1
    assert summary.json()["synced"] == 1

    events = client.get("/api/events?limit=10&offset=0")
    assert events.status_code == 200
    assert events.json()["total"] >= 1

    # Delete device
    assert client.delete(f"/api/devices/{device_id}").status_code == 200
    assert client.get(f"/api/devices/{device_id}").status_code == 404


def test_configuration_push_and_offline_retention(api_env) -> None:
    """PUT /configuration pushes via gRPC; offline failure retains desired config."""
    client, _, _, dev_store, dev_server, dev_port = api_env
    onboard = client.post(
        "/api/devices",
        json={"management_ip": "127.0.0.1", "grpc_port": dev_port},
    ).json()
    device_id = onboard["device_id"]

    # Live push
    res = client.put(
        f"/api/devices/{device_id}/configuration",
        json={
            "device_name": "ap-1",
            "mac_address": "AA:BB:CC:DD:EE:01",
            "ssid": "Live-WLAN",
            "vlan_id": 100,
            "location": "Floor-1",
            "device_type": "WiFi6-AP",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["sync_status"] == "SYNCED"
    assert body["desired_version"] == 1
    assert body["applied_version"] == 1
    assert body["live_configuration"]["ssid"] == "Live-WLAN"
    assert dev_store.get_configuration().ssid == "Live-WLAN"

    # Invalid VLAN -> 422
    bad_vlan = client.put(
        f"/api/devices/{device_id}/configuration",
        json={"ssid": "Bad", "vlan_id": 5000},
    )
    assert bad_vlan.status_code == 422

    # Stop device -> 503 DEVICE_UNREACHABLE, desired config retained in DB
    dev_server.stop(grace=0.5)
    offline_res = client.put(
        f"/api/devices/{device_id}/configuration",
        json={"ssid": "Pending-WLAN", "vlan_id": 200},
    )
    assert offline_res.status_code == 503
    assert offline_res.json()["error"] == "DEVICE_UNREACHABLE"

    get_cfg = client.get(f"/api/devices/{device_id}/configuration")
    assert get_cfg.status_code == 200
    cfg_body = get_cfg.json()
    assert cfg_body["ssid"] == "Pending-WLAN"
    assert cfg_body["sync_status"] == "DEVICE_UNREACHABLE"
    assert cfg_body["live_reachable"] is False

    # Removed /config aliases return 404
    assert client.get(f"/api/devices/{device_id}/config").status_code == 404
    assert (
        client.put(
            f"/api/devices/{device_id}/config",
            json={"ssid": "Alias-Test"},
        ).status_code
        == 404
    )


def test_redundant_and_ipam_routes_removed_and_openapi_clean(
    api_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only canonical Swagger paths/tags exist, removed routes 404, DB errors sanitize."""
    client, app, *_ = api_env
    assert client.get("/healthz").status_code == 404
    assert client.get("/api/ip/available").status_code == 404
    assert client.get("/api/ip/allocations").status_code == 404
    assert client.post("/api/ip/allocations", json={"device_id": 1}).status_code == 404

    spec = client.get("/openapi.json").json()
    expected_paths = {
        "/health",
        "/api/devices",
        "/api/devices/{device_id}",
        "/api/devices/{device_id}/configuration",
        "/api/devices/{device_id}/status",
        "/api/devices/{device_id}/history",
        "/api/summary",
        "/api/events",
    }
    assert set(spec["paths"].keys()) == expected_paths
    assert [t["name"] for t in spec["tags"]] == [
        "Health",
        "AP Management",
        "Configuration",
        "Health Monitoring",
        "Event Logs",
    ]

    def _boom():
        raise ControllerDatabaseError("secret /tmp/db path")

    monkeypatch.setattr(app.state.container.device_service, "list_devices", _boom)
    res = client.get("/api/devices")
    assert res.status_code == 500
    assert res.json()["error"] == "DATABASE_ERROR"
    assert "secret" not in res.json()["message"]
