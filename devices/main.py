"""Entry point for running a simulated AP device container."""

import logging
import os
import signal
import sys
import threading

from devices.grpc_server import DeviceGrpcServer
from devices.store import DeviceStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set.")
    return value


def main() -> int:
    """Initialize device SQLite DB and run the DeviceService gRPC server."""
    device_uid = _require_env("DEVICE_ID")
    device_name = os.environ.get("DEVICE_NAME", device_uid).strip() or device_uid
    mac_address = os.environ.get("DEVICE_MAC") or None
    device_type = os.environ.get("DEVICE_TYPE", "WLAN-AP").strip() or "WLAN-AP"
    location = os.environ.get("DEVICE_LOCATION") or None
    management_ip = os.environ.get("DEVICE_MANAGEMENT_IP", "127.0.0.1").strip()
    grpc_host = os.environ.get("DEVICE_GRPC_HOST", "0.0.0.0").strip()
    grpc_port = int(os.environ.get("DEVICE_GRPC_PORT", "50051"))
    db_path = os.environ.get("DEVICE_DB_PATH") or None

    store = DeviceStore(db_path=db_path)
    identity = store.initialize(
        device_uid=device_uid,
        device_name=device_name,
        management_ip=management_ip,
        device_type=device_type,
        mac_address=mac_address,
        location=location,
    )
    server = DeviceGrpcServer(store=store, host=grpc_host, port=grpc_port)
    bound_port = server.start()

    logger.info(
        "Simulated device started: DEVICE_ID=%s name=%s ip=%s port=%s",
        identity.device_uid,
        identity.device_name,
        identity.management_ip,
        bound_port,
    )

    stop_event = threading.Event()

    def _shutdown_handler(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; shutting down device '%s'...", signum, device_uid)
        stop_event.set()

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    stop_event.wait()
    server.stop(grace=2.0)
    logger.info("Simulated device '%s' stopped cleanly.", device_uid)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        logger.error("Device startup failed: %s", exc)
        raise SystemExit(1)
