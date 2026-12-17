"""Tests for independent per-device SQLite databases and persistence."""

from pathlib import Path

import pytest

from devices.store import DeviceConfigValidationError, DeviceStore


def test_independent_databases_per_device(tmp_path: Path) -> None:
    """Each simulated device persists strictly to its own SQLite database."""
    db1 = tmp_path / "ap1.db"
    db2 = tmp_path / "ap2.db"

    store1 = DeviceStore(db_path=db1)
    store2 = DeviceStore(db_path=db2)

    store1.initialize("ap-01", "ap-1", "172.28.0.11", mac_address="aa:bb:cc:dd:ee:01")
    store2.initialize("ap-02", "ap-2", "172.28.0.12", mac_address="aa:bb:cc:dd:ee:02")

    store1.apply_configuration(
        device_name="ap-1",
        mac_address="AA:BB:CC:DD:EE:01",
        ssid="Corp-1",
        vlan_id=10,
        location="Floor-1",
        device_type="WiFi6-AP",
        desired_version=3,
    )

    cfg1 = store1.get_configuration()
    cfg2 = store2.get_configuration()

    assert cfg1.ssid == "Corp-1"
    assert cfg1.config_version == 3
    assert cfg2.ssid is None
    assert cfg2.config_version == 0
    assert store1.get_identity().device_uid == "ap-01"
    assert store2.get_identity().device_uid == "ap-02"


def test_device_database_survives_simulated_restart(tmp_path: Path) -> None:
    """Re-initializing DeviceStore against existing DB file retains config & version."""
    db_path = tmp_path / "persistent_ap.db"
    store = DeviceStore(db_path=db_path)
    store.initialize("ap-01", "ap-1", "172.28.0.11", device_type="WiFi6-AP")
    applied = store.apply_configuration(
        device_name="ap-1-renamed",
        mac_address="00:11:22:33:44:55",
        ssid="Campus-5G",
        vlan_id=100,
        location="Lab-B",
        device_type="WiFi6E-AP",
        desired_version=2,
    )
    assert applied.config_version == 2
    assert applied.updated_at is not None

    # Simulate container restart with a new DeviceStore instance.
    restarted_store = DeviceStore(db_path=db_path)
    restarted_identity = restarted_store.initialize("ap-01", "ap-1", "172.28.0.11")
    restarted_cfg = restarted_store.get_configuration()

    assert restarted_identity.device_uid == "ap-01"
    assert restarted_identity.device_name == "ap-1-renamed"
    assert restarted_cfg.ssid == "Campus-5G"
    assert restarted_cfg.vlan_id == 100
    assert restarted_cfg.config_version == 2
    assert restarted_cfg.updated_at == applied.updated_at


@pytest.mark.parametrize(
    "kwargs",
    [
        {"device_name": ""},
        {"device_name": "ap-1", "mac_address": "not-a-mac"},
        {"device_name": "ap-1", "vlan_id": 5000},
        {"device_name": "ap-1", "ssid": "S" * 33},
    ],
)
def test_device_validation_rejects_invalid_configurations(
    tmp_path: Path,
    kwargs: dict[str, object],
) -> None:
    """Invalid config fields fail validation without altering stored version."""
    store = DeviceStore(db_path=tmp_path / "val.db")
    store.initialize("ap-01", "ap-1", "172.28.0.11")

    with pytest.raises(DeviceConfigValidationError):
        store.apply_configuration(**kwargs)  # type: ignore[arg-type]

    assert store.get_configuration().config_version == 0
