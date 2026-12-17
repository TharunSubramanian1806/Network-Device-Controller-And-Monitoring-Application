"""Controller-side gRPC client communicating with simulated device servers."""

from dataclasses import dataclass
from datetime import datetime, timezone

import grpc

from controller.exceptions import (
    ConfigurationDeliveryError,
    DeviceUnreachableError,
    GRPCCommunicationError,
)
from proto import wlc_pb2, wlc_pb2_grpc


@dataclass(frozen=True, slots=True)
class RemoteDeviceInfo:
    """Device identity returned by GetDeviceInfo RPC."""

    device_uid: str
    device_name: str
    mac_address: str | None
    device_type: str
    management_ip: str
    location: str | None
    config_version: int


@dataclass(frozen=True, slots=True)
class RemoteDeviceConfig:
    """Device configuration fields sent/received via gRPC."""

    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None


@dataclass(frozen=True, slots=True)
class ApplyConfigAck:
    """Acknowledgement returned by ApplyConfiguration RPC."""

    success: bool
    applied_version: int
    updated_at: str
    message: str


@dataclass(frozen=True, slots=True)
class RemoteConfigurationResult:
    """Applied configuration snapshot returned by GetConfiguration RPC."""

    config: RemoteDeviceConfig
    config_version: int
    updated_at: str


@dataclass(frozen=True, slots=True)
class EchoResult:
    """Health-check response returned by Echo RPC."""

    alive: bool
    device_uid: str
    timestamp_utc: str
    config_version: int


def _map_rpc_error(exc: grpc.RpcError, target: str) -> GRPCCommunicationError:
    """Map gRPC transport/status errors to controller domain exceptions."""
    code = exc.code() if hasattr(exc, "code") else None
    details = exc.details() if hasattr(exc, "details") else str(exc)

    if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return DeviceUnreachableError(
            f"Device at {target} is unreachable ({code.name}): {details}"
        )
    if code == grpc.StatusCode.INVALID_ARGUMENT:
        return ConfigurationDeliveryError(
            f"Device at {target} rejected request: {details}"
        )
    return GRPCCommunicationError(
        f"gRPC communication error with {target} ({code}): {details}"
    )


class ControllerGrpcClient:
    """Stateless gRPC client connecting to device endpoints on demand."""

    def __init__(self, default_timeout_seconds: float = 5.0) -> None:
        if default_timeout_seconds <= 0:
            raise ValueError("default_timeout_seconds must be positive.")
        self._default_timeout = default_timeout_seconds

    def _resolve_timeout(self, timeout: float | None) -> float:
        return self._default_timeout if timeout is None else timeout

    def get_device_info(
        self,
        management_ip: str,
        grpc_port: int = 50051,
        timeout: float | None = None,
    ) -> RemoteDeviceInfo:
        """Call GetDeviceInfo on a target device during onboarding."""
        target = f"{management_ip}:{grpc_port}"
        deadline = self._resolve_timeout(timeout)
        try:
            with grpc.insecure_channel(target) as channel:
                stub = wlc_pb2_grpc.DeviceServiceStub(channel)
                resp = stub.GetDeviceInfo(
                    wlc_pb2.DeviceInfoRequest(requester="wlc-controller"),
                    timeout=deadline,
                )
        except grpc.RpcError as exc:
            raise _map_rpc_error(exc, target) from exc

        return RemoteDeviceInfo(
            device_uid=str(resp.device_id),
            device_name=str(resp.device_name),
            mac_address=resp.mac_address or None,
            device_type=str(resp.device_type),
            management_ip=str(resp.management_ip),
            location=resp.location or None,
            config_version=int(resp.config_version),
        )

    def apply_configuration(
        self,
        management_ip: str,
        grpc_port: int,
        desired_version: int,
        config: RemoteDeviceConfig,
        timeout: float | None = None,
    ) -> ApplyConfigAck:
        """Call ApplyConfiguration on a target device and return its ack."""
        target = f"{management_ip}:{grpc_port}"
        deadline = self._resolve_timeout(timeout)
        request = wlc_pb2.ApplyConfigurationRequest(
            desired_version=desired_version,
            config=wlc_pb2.DeviceConfig(
                device_name=config.device_name,
                mac_address=config.mac_address or "",
                ssid=config.ssid or "",
                vlan_id=config.vlan_id or 0,
                location=config.location or "",
                device_type=config.device_type or "",
            ),
        )
        try:
            with grpc.insecure_channel(target) as channel:
                stub = wlc_pb2_grpc.DeviceServiceStub(channel)
                resp = stub.ApplyConfiguration(request, timeout=deadline)
        except grpc.RpcError as exc:
            mapped = _map_rpc_error(exc, target)
            if isinstance(mapped, DeviceUnreachableError):
                raise mapped from exc
            raise ConfigurationDeliveryError(str(mapped)) from exc

        return ApplyConfigAck(
            success=bool(resp.success),
            applied_version=int(resp.applied_version),
            updated_at=str(resp.updated_at),
            message=str(resp.message),
        )

    def get_configuration(
        self,
        management_ip: str,
        grpc_port: int = 50051,
        timeout: float | None = None,
    ) -> RemoteConfigurationResult:
        """Call GetConfiguration on a target device to read its applied state."""
        target = f"{management_ip}:{grpc_port}"
        deadline = self._resolve_timeout(timeout)
        try:
            with grpc.insecure_channel(target) as channel:
                stub = wlc_pb2_grpc.DeviceServiceStub(channel)
                resp = stub.GetConfiguration(
                    wlc_pb2.GetConfigurationRequest(),
                    timeout=deadline,
                )
        except grpc.RpcError as exc:
            raise _map_rpc_error(exc, target) from exc

        cfg = resp.config
        return RemoteConfigurationResult(
            config=RemoteDeviceConfig(
                device_name=str(cfg.device_name),
                mac_address=cfg.mac_address or None,
                ssid=cfg.ssid or None,
                vlan_id=int(cfg.vlan_id) if cfg.vlan_id > 0 else None,
                location=cfg.location or None,
                device_type=cfg.device_type or None,
            ),
            config_version=int(resp.config_version),
            updated_at=str(resp.updated_at),
        )

    def echo(
        self,
        management_ip: str,
        grpc_port: int = 50051,
        sequence: int = 1,
        timeout: float | None = None,
    ) -> EchoResult:
        """Call Echo on a target device for periodic health checking."""
        target = f"{management_ip}:{grpc_port}"
        deadline = self._resolve_timeout(timeout)
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            with grpc.insecure_channel(target) as channel:
                stub = wlc_pb2_grpc.DeviceServiceStub(channel)
                resp = stub.Echo(
                    wlc_pb2.EchoRequest(sequence=sequence, timestamp_utc=now_iso),
                    timeout=deadline,
                )
        except grpc.RpcError as exc:
            raise _map_rpc_error(exc, target) from exc

        return EchoResult(
            alive=bool(resp.alive),
            device_uid=str(resp.device_id),
            timestamp_utc=str(resp.timestamp_utc),
            config_version=int(resp.config_version),
        )
