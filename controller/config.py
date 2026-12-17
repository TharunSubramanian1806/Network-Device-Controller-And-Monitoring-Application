"""Centralized configuration for the Wireless LAN Controller backend."""

from dataclasses import dataclass
import os
from pathlib import Path

DEFAULT_ALLOWED_CHANNELS: tuple[int, ...] = (
    *range(1, 15),
    36, 40, 44, 48,
    52, 56, 60, 64,
    100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140, 144,
    149, 153, 157, 161, 165,
)
DEFAULT_ALLOWED_CHANNEL_WIDTHS: tuple[int, ...] = (20, 40, 80, 160)
DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)


def _parse_cors_origins(raw_value: str | None) -> tuple[str, ...]:
    """Parse comma-separated CORS origins from environment variable."""
    if not raw_value:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(item.strip() for item in raw_value.split(",") if item.strip())
    return origins or DEFAULT_CORS_ORIGINS


@dataclass(frozen=True, slots=True)
class ControllerSettings:
    """Immutable controller configuration loaded from defaults or environment."""

    db_path: Path | None = None
    rest_host: str = "0.0.0.0"
    rest_port: int = 8000
    default_device_grpc_port: int = 50051
    grpc_timeout_seconds: float = 5.0
    health_check_interval_seconds: float = 60.0
    echo_timeout_seconds: float = 5.0
    offline_failure_threshold: int = 2
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    min_ssid_length: int = 1
    max_ssid_length: int = 32
    min_vlan_id: int = 1
    max_vlan_id: int = 4094
    min_tx_power_dbm: float = 0.0
    max_tx_power_dbm: float = 30.0
    allowed_channels: tuple[int, ...] = DEFAULT_ALLOWED_CHANNELS
    allowed_channel_widths_mhz: tuple[int, ...] = DEFAULT_ALLOWED_CHANNEL_WIDTHS

    @classmethod
    def from_env(cls) -> "ControllerSettings":
        """Build ControllerSettings from WLC_* environment variables."""
        raw_db_path = os.environ.get("WLC_DB_PATH") or os.environ.get(
            "WIRELESS_CONTROLLER_DB_PATH"
        )
        return cls(
            db_path=Path(raw_db_path) if raw_db_path else None,
            rest_host=os.environ.get("WLC_REST_HOST", "0.0.0.0"),
            rest_port=int(os.environ.get("WLC_REST_PORT", "8000")),
            default_device_grpc_port=int(
                os.environ.get("WLC_DEVICE_GRPC_PORT", "50051")
            ),
            grpc_timeout_seconds=float(
                os.environ.get("WLC_GRPC_TIMEOUT_SECONDS", "5.0")
            ),
            health_check_interval_seconds=float(
                os.environ.get("WLC_HEALTH_CHECK_INTERVAL_SECONDS", "60.0")
            ),
            echo_timeout_seconds=float(
                os.environ.get("WLC_ECHO_TIMEOUT_SECONDS", "5.0")
            ),
            offline_failure_threshold=int(
                os.environ.get("WLC_OFFLINE_FAILURE_THRESHOLD", "2")
            ),
            cors_origins=_parse_cors_origins(os.environ.get("WLC_CORS_ORIGINS")),
            min_tx_power_dbm=float(os.environ.get("WLC_MIN_TX_POWER_DBM", "0.0")),
            max_tx_power_dbm=float(os.environ.get("WLC_MAX_TX_POWER_DBM", "30.0")),
        )
