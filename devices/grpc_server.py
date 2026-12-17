"""Device-side gRPC server exposing DeviceService RPCs."""

from concurrent import futures
from datetime import datetime, timezone
import logging

import grpc

from devices.store import DeviceConfigValidationError, DeviceStore
from proto import wlc_pb2, wlc_pb2_grpc

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeviceServiceServicer(wlc_pb2_grpc.DeviceServiceServicer):
    """gRPC servicer running inside each simulated AP device container."""

    def __init__(self, store: DeviceStore) -> None:
        self._store = store

    def GetDeviceInfo(self, request, context):
        """Return device identity and metadata from local device SQLite DB."""
        del request, context
        identity = self._store.get_identity()
        config = self._store.get_configuration()
        return wlc_pb2.DeviceInfoResponse(
            device_id=identity.device_uid,
            device_name=identity.device_name,
            mac_address=identity.mac_address or "",
            device_type=identity.device_type,
            management_ip=identity.management_ip,
            location=identity.location or "",
            config_version=config.config_version,
        )

    def ApplyConfiguration(self, request, context):
        """Validate, persist to local SQLite DB, and acknowledge configuration."""
        if not request.HasField("config"):
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details("Configuration payload is required.")
            return wlc_pb2.ApplyConfigurationResponse(
                success=False,
                applied_version=self._store.get_configuration().config_version,
                updated_at=_utc_now_iso(),
                message="Configuration payload is required.",
            )

        cfg = request.config
        desired_version = (
            int(request.desired_version) if request.desired_version > 0 else None
        )
        try:
            applied = self._store.apply_configuration(
                device_name=cfg.device_name,
                mac_address=cfg.mac_address or None,
                ssid=cfg.ssid or None,
                vlan_id=int(cfg.vlan_id) if cfg.vlan_id > 0 else None,
                location=cfg.location or None,
                device_type=cfg.device_type or None,
                desired_version=desired_version,
            )
        except DeviceConfigValidationError as exc:
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(exc))
            current = self._store.get_configuration()
            return wlc_pb2.ApplyConfigurationResponse(
                success=False,
                applied_version=current.config_version,
                updated_at=current.updated_at or "",
                message=str(exc),
            )

        logger.info(
            "Applied configuration v%s to local device DB (name=%s ssid=%s vlan=%s)",
            applied.config_version,
            applied.device_name,
            applied.ssid,
            applied.vlan_id,
        )
        return wlc_pb2.ApplyConfigurationResponse(
            success=True,
            applied_version=applied.config_version,
            updated_at=applied.updated_at or _utc_now_iso(),
            message="Configuration validated and persisted to device SQLite database.",
        )

    def GetConfiguration(self, request, context):
        """Return currently applied configuration and version from local SQLite DB."""
        del request, context
        applied = self._store.get_configuration()
        return wlc_pb2.GetConfigurationResponse(
            config=wlc_pb2.DeviceConfig(
                device_name=applied.device_name,
                mac_address=applied.mac_address or "",
                ssid=applied.ssid or "",
                vlan_id=applied.vlan_id or 0,
                location=applied.location or "",
                device_type=applied.device_type or "",
            ),
            config_version=applied.config_version,
            updated_at=applied.updated_at or "",
        )

    def Echo(self, request, context):
        """Respond to controller health-check Echo requests."""
        del request, context
        identity = self._store.get_identity()
        config = self._store.get_configuration()
        return wlc_pb2.EchoResponse(
            alive=True,
            device_id=identity.device_uid,
            timestamp_utc=_utc_now_iso(),
            config_version=config.config_version,
        )


class DeviceGrpcServer:
    """Lifecycle wrapper for a simulated device's gRPC server."""

    def __init__(
        self,
        store: DeviceStore,
        host: str = "0.0.0.0",
        port: int = 50051,
        max_workers: int = 10,
    ) -> None:
        self._store = store
        self._host = host
        self._port = port
        self._max_workers = max_workers
        self._server: grpc.Server | None = None
        self._bound_port: int | None = None

    @property
    def bound_port(self) -> int:
        """Return the active listening TCP port."""
        if self._bound_port is None:
            raise RuntimeError("Device gRPC server has not been started.")
        return self._bound_port

    def start(self) -> int:
        """Start serving DeviceService over gRPC and return bound port."""
        if self._server is not None:
            return self.bound_port

        server = grpc.server(futures.ThreadPoolExecutor(max_workers=self._max_workers))
        wlc_pb2_grpc.add_DeviceServiceServicer_to_server(
            DeviceServiceServicer(self._store),
            server,
        )
        bound_port = server.add_insecure_port(f"{self._host}:{self._port}")
        if bound_port == 0:
            raise RuntimeError(
                f"Failed to bind device gRPC server on {self._host}:{self._port}."
            )
        server.start()
        self._server = server
        self._bound_port = bound_port
        return bound_port

    def wait_for_termination(self) -> None:
        """Block until the gRPC server stops."""
        if self._server is not None:
            self._server.wait_for_termination()

    def stop(self, grace: float = 2.0) -> None:
        """Gracefully shut down the device gRPC server."""
        if self._server is not None:
            self._server.stop(grace=grace).wait()
            self._server = None
            self._bound_port = None
