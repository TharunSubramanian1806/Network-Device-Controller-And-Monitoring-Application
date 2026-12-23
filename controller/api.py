"""FastAPI REST API, service container, and exception handlers."""

from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from controller.config import ControllerSettings
from controller.config_service import ConfigurationService
from controller.device_service import DeviceDetails, DeviceService
from controller.event_service import EventService
from controller.exceptions import (
    ConfigurationDeliveryError,
    ConfigurationNotFoundError,
    ConfigurationValidationError,
    ControllerDatabaseError,
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceUnreachableError,
    DeviceValidationError,
    GRPCCommunicationError,
    ImmutableFieldError,
    InvalidDeviceResponseError,
)
from controller.grpc_client import ControllerGrpcClient
from controller.schemas import (
    ConfigurationResponse,
    ConfigurationUpdateRequest,
    DeviceDeleteResponse,
    DeviceHistoryResponse,
    DeviceListResponse,
    DeviceOnboardRequest,
    DeviceResponse,
    DeviceStatusResponse,
    DeviceUpdateRequest,
    ErrorResponseModel,
    EventListResponse,
    EventRecordResponse,
    HealthResponse,
    MonitoringSummaryResponse,
    StatusHistoryItemResponse,
)
from controller.status_service import AsyncHealthMonitor, DeviceStatusRecord, StatusService
from database.db import close_connection, get_connection
from database.devices import list_devices as db_list_devices
from database.init_db import initialize_database

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ControllerContainer:
    """Holds per-application controller services without global mutable state."""

    settings: ControllerSettings
    grpc_client: ControllerGrpcClient
    device_service: DeviceService
    config_service: ConfigurationService
    status_service: StatusService
    event_service: EventService
    health_monitor: AsyncHealthMonitor


def build_container(settings: ControllerSettings) -> ControllerContainer:
    """Assemble and wire all controller services from settings."""
    grpc_client = ControllerGrpcClient(
        default_timeout_seconds=settings.grpc_timeout_seconds
    )
    device_service = DeviceService(
        settings=settings,
        grpc_client=grpc_client,
        db_path=settings.db_path,
    )
    config_service = ConfigurationService(
        settings=settings,
        grpc_client=grpc_client,
        db_path=settings.db_path,
    )
    status_service = StatusService(
        grpc_client=grpc_client,
        config_service=config_service,
        db_path=settings.db_path,
        echo_timeout_seconds=settings.echo_timeout_seconds,
        offline_failure_threshold=settings.offline_failure_threshold,
    )
    event_service = EventService(db_path=settings.db_path)
    health_monitor = AsyncHealthMonitor(
        status_service=status_service,
        check_interval_seconds=settings.health_check_interval_seconds,
    )
    return ControllerContainer(
        settings=settings,
        grpc_client=grpc_client,
        device_service=device_service,
        config_service=config_service,
        status_service=status_service,
        event_service=event_service,
        health_monitor=health_monitor,
    )


def _error_response(
    status_code: int,
    error_code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    """Create a standardized JSON error response."""
    payload = ErrorResponseModel(
        error=error_code,
        message=message,
        details=details,
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


def _register_exception_handlers(app: FastAPI) -> None:
    """Register FastAPI exception handlers for consistent JSON error payloads."""

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        issues = [
            {
                "field": ".".join(str(part) for part in err.get("loc", ())),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "VALIDATION_ERROR",
            "Request validation failed.",
            details={"issues": issues},
        )

    @app.exception_handler(ConfigurationValidationError)
    async def _handle_config_validation(
        _request: Request,
        exc: ConfigurationValidationError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "CONFIGURATION_VALIDATION_ERROR",
            str(exc),
        )

    @app.exception_handler(ImmutableFieldError)
    async def _handle_immutable_field(
        _request: Request,
        exc: ImmutableFieldError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_400_BAD_REQUEST,
            "IMMUTABLE_FIELD",
            str(exc),
        )

    @app.exception_handler(DeviceValidationError)
    async def _handle_device_validation(
        _request: Request,
        exc: DeviceValidationError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_400_BAD_REQUEST,
            "INVALID_DEVICE",
            str(exc),
        )

    @app.exception_handler(DeviceNotFoundError)
    async def _handle_device_not_found(
        _request: Request,
        exc: DeviceNotFoundError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_404_NOT_FOUND,
            "DEVICE_NOT_FOUND",
            str(exc),
        )

    @app.exception_handler(ConfigurationNotFoundError)
    async def _handle_config_not_found(
        _request: Request,
        exc: ConfigurationNotFoundError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_404_NOT_FOUND,
            "CONFIGURATION_NOT_FOUND",
            str(exc),
        )

    @app.exception_handler(DeviceAlreadyExistsError)
    async def _handle_device_exists(
        _request: Request,
        exc: DeviceAlreadyExistsError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_409_CONFLICT,
            "DEVICE_ALREADY_EXISTS",
            str(exc),
        )

    @app.exception_handler(DeviceUnreachableError)
    async def _handle_device_unreachable(
        _request: Request,
        exc: DeviceUnreachableError,
    ) -> JSONResponse:
        details = (
            {"configuration": asdict(exc.saved_configuration)}
            if exc.saved_configuration is not None
            else None
        )
        return _error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DEVICE_UNREACHABLE",
            str(exc),
            details=details,
        )

    @app.exception_handler(InvalidDeviceResponseError)
    async def _handle_invalid_device_response(
        _request: Request,
        exc: InvalidDeviceResponseError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_502_BAD_GATEWAY,
            "INVALID_DEVICE_RESPONSE",
            str(exc),
        )

    @app.exception_handler(ConfigurationDeliveryError)
    async def _handle_delivery_error(
        _request: Request,
        exc: ConfigurationDeliveryError,
    ) -> JSONResponse:
        details = (
            {"configuration": asdict(exc.saved_configuration)}
            if exc.saved_configuration is not None
            else None
        )
        return _error_response(
            status.HTTP_502_BAD_GATEWAY,
            "CONFIGURATION_DELIVERY_FAILED",
            str(exc),
            details=details,
        )

    @app.exception_handler(GRPCCommunicationError)
    async def _handle_grpc_error(
        _request: Request,
        exc: GRPCCommunicationError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_502_BAD_GATEWAY,
            "GRPC_COMMUNICATION_ERROR",
            str(exc),
        )

    @app.exception_handler(ControllerDatabaseError)
    async def _handle_database_error(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.error("Controller database error: %s", exc)
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "DATABASE_ERROR",
            "An internal database error occurred.",
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled controller error: %s", exc)
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "INTERNAL_SERVER_ERROR",
            "An unexpected internal server error occurred.",
        )


def _to_device_response(device: DeviceDetails) -> DeviceResponse:
    """Convert DeviceDetails dataclass to Pydantic DeviceResponse."""
    return DeviceResponse(**asdict(device))


def _to_device_status_response(
    device: DeviceDetails,
    status_rec: DeviceStatusRecord,
) -> DeviceStatusResponse:
    """Assemble DeviceStatusResponse from device metadata and status record."""
    return DeviceStatusResponse(
        device_id=device.device_id,
        device_name=device.device_name,
        status=status_rec.status,
        consecutive_failures=status_rec.consecutive_failures,
        last_heartbeat=status_rec.last_heartbeat,
        last_status_change=status_rec.last_status_change,
    )


def _get_container(request: Request) -> ControllerContainer:
    """Dependency providing the app's ControllerContainer."""
    return request.app.state.container


_OPENAPI_TAGS = [
    {
        "name": "Health",
        "description": "Controller liveness, SQLite connectivity, and Echo monitor status.",
    },
    {
        "name": "AP Management",
        "description": "Access Point onboarding via gRPC GetDeviceInfo, listing, retrieval, metadata updates, and deletion.",
    },
    {
        "name": "Configuration",
        "description": "Desired AP configuration storage and gRPC ApplyConfiguration / GetConfiguration synchronization.",
    },
    {
        "name": "Health Monitoring",
        "description": "Periodic gRPC Echo device health status, transition history, and monitoring summary.",
    },
    {
        "name": "Event Logs",
        "description": "Controller and device audit trail for onboarding, configuration, and health transitions.",
    },
]


def create_app(
    settings: ControllerSettings | None = None,
    start_monitor: bool = True,
) -> FastAPI:
    """Create and configure the Wireless LAN Controller FastAPI application."""
    resolved_settings = settings or ControllerSettings.from_env()
    container = build_container(resolved_settings)

    @asynccontextmanager
    async def lifespan(_app_instance: FastAPI):
        initialize_database(resolved_settings.db_path)
        if start_monitor:
            await container.health_monitor.start()
            logger.info(
                "AsyncHealthMonitor started (interval=%.1fs, echo_timeout=%.1fs).",
                resolved_settings.health_check_interval_seconds,
                resolved_settings.echo_timeout_seconds,
            )
        try:
            yield
        finally:
            if start_monitor:
                await container.health_monitor.stop()
                logger.info("AsyncHealthMonitor stopped cleanly.")

    app = FastAPI(
        title="Simulated Wireless LAN Controller API",
        description=(
            "REST API for device onboarding via gRPC GetDeviceInfo, configuration "
            "synchronization, periodic Echo health monitoring, and event logs."
        ),
        version="2.0.0",
        openapi_tags=_OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.state.container = container

    _register_exception_handlers(app)

    ContainerDep = Annotated[ControllerContainer, Depends(_get_container)]
    DeviceIdPath = Annotated[int, Path(..., ge=1, description="Registered AP device ID")]

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["Health"],
        summary="Check controller health",
    )
    def get_health(ctrl: ContainerDep) -> HealthResponse:
        """Check controller REST, SQLite, and background monitor health."""
        db_state = "connected"
        total_devices = 0
        conn = None
        try:
            conn = get_connection(ctrl.settings.db_path)
            total_devices = len(db_list_devices(conn))
        except Exception:
            db_state = "error"
        finally:
            close_connection(conn)

        return HealthResponse(
            status="ok" if db_state == "connected" else "degraded",
            database=db_state,
            health_monitor=(
                "running" if ctrl.health_monitor.is_running else "stopped"
            ),
            total_devices=total_devices,
        )

    @app.post(
        "/api/devices",
        response_model=DeviceResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["AP Management"],
    )
    def onboard_device(
        body: DeviceOnboardRequest,
        ctrl: ContainerDep,
    ) -> DeviceResponse:
        """Onboard an AP device by calling GetDeviceInfo on its management IP."""
        device = ctrl.device_service.onboard_device(
            management_ip=body.management_ip,
            grpc_port=body.grpc_port,
        )
        return _to_device_response(device)

    @app.get("/api/devices", response_model=DeviceListResponse, tags=["AP Management"])
    def list_devices(ctrl: ContainerDep) -> DeviceListResponse:
        """List all registered AP devices."""
        devices = [_to_device_response(d) for d in ctrl.device_service.list_devices()]
        return DeviceListResponse(devices=devices, total=len(devices))

    @app.get(
        "/api/devices/{device_id}",
        response_model=DeviceResponse,
        tags=["AP Management"],
    )
    def get_device(device_id: DeviceIdPath, ctrl: ContainerDep) -> DeviceResponse:
        """Retrieve details for a specific registered AP device."""
        return _to_device_response(ctrl.device_service.get_device(device_id))

    @app.put(
        "/api/devices/{device_id}",
        response_model=DeviceResponse,
        tags=["AP Management"],
    )
    def update_device(
        device_id: DeviceIdPath,
        body: DeviceUpdateRequest,
        ctrl: ContainerDep,
    ) -> DeviceResponse:
        """Update editable metadata for an AP (management_ip is immutable)."""
        fields_set = body.model_fields_set
        kwargs: dict[str, object] = {}
        if "device_name" in fields_set:
            kwargs["device_name"] = body.device_name
        if "mac_address" in fields_set:
            kwargs["mac_address"] = body.mac_address
        if "location" in fields_set:
            kwargs["location"] = body.location
        if "device_type" in fields_set:
            kwargs["device_type"] = body.device_type
        if "management_ip" in fields_set and body.management_ip is not None:
            kwargs["management_ip"] = body.management_ip

        updated = ctrl.device_service.update_device(device_id, **kwargs)
        return _to_device_response(updated)

    @app.delete(
        "/api/devices/{device_id}",
        response_model=DeviceDeleteResponse,
        tags=["AP Management"],
    )
    def delete_device(
        device_id: DeviceIdPath,
        ctrl: ContainerDep,
    ) -> DeviceDeleteResponse:
        """Delete an AP device registration."""
        ctrl.device_service.delete_device(device_id)
        return DeviceDeleteResponse(
            message=f"Device {device_id} deleted.",
            device_id=device_id,
        )

    @app.get(
        "/api/devices/{device_id}/status",
        response_model=DeviceStatusResponse,
        tags=["Health Monitoring"],
    )
    def get_device_status(
        device_id: DeviceIdPath,
        ctrl: ContainerDep,
    ) -> DeviceStatusResponse:
        """Retrieve operational health status and consecutive failure count."""
        device = ctrl.device_service.get_device(device_id)
        status_rec = ctrl.status_service.get_status(device_id)
        return _to_device_status_response(device, status_rec)

    @app.post(
        "/api/devices/{device_id}/health-check",
        response_model=DeviceStatusResponse,
        tags=["Health Monitoring"],
        summary="Run an immediate AP health check",
    )
    def check_device_health(
        device_id: DeviceIdPath,
        ctrl: ContainerDep,
    ) -> DeviceStatusResponse:
        """Trigger an immediate gRPC Echo check for device_id and return updated status."""
        device = ctrl.device_service.get_device(device_id)
        status_rec = ctrl.status_service.check_device_health(device_id)
        return _to_device_status_response(device, status_rec)

    @app.get(
        "/api/devices/{device_id}/history",
        response_model=DeviceHistoryResponse,
        tags=["Health Monitoring"],
    )
    def get_device_history(
        device_id: DeviceIdPath,
        ctrl: ContainerDep,
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> DeviceHistoryResponse:
        """Retrieve status transition history for a registered device."""
        records, total = ctrl.status_service.get_status_history(
            device_id=device_id,
            limit=limit,
            offset=offset,
        )
        return DeviceHistoryResponse(
            device_id=device_id,
            history=[StatusHistoryItemResponse(**asdict(r)) for r in records],
            total=total,
            limit=limit,
            offset=offset,
        )

    @app.get(
        "/api/summary",
        response_model=MonitoringSummaryResponse,
        tags=["Health Monitoring"],
    )
    def get_monitoring_summary(ctrl: ContainerDep) -> MonitoringSummaryResponse:
        """Return aggregated device health and configuration sync counts."""
        summary = ctrl.status_service.get_monitoring_summary()
        return MonitoringSummaryResponse(**asdict(summary))

    @app.get(
        "/api/devices/{device_id}/configuration",
        response_model=ConfigurationResponse,
        tags=["Configuration"],
        summary="Get AP configuration",
    )
    def get_configuration(
        device_id: DeviceIdPath,
        ctrl: ContainerDep,
    ) -> ConfigurationResponse:
        """Retrieve desired controller config and live device config if reachable."""
        config = ctrl.config_service.get_configuration(device_id, fetch_live=True)
        return ConfigurationResponse(**asdict(config))

    @app.put(
        "/api/devices/{device_id}/configuration",
        response_model=ConfigurationResponse,
        tags=["Configuration"],
        summary="Update and push AP configuration",
    )
    def update_configuration(
        device_id: DeviceIdPath,
        body: ConfigurationUpdateRequest,
        ctrl: ContainerDep,
    ) -> ConfigurationResponse:
        """Store desired configuration, push via gRPC ApplyConfiguration, and verify sync."""
        fields_set = body.model_fields_set
        kwargs: dict[str, object] = {}
        if "device_name" in fields_set:
            kwargs["device_name"] = body.device_name
        if "mac_address" in fields_set:
            kwargs["mac_address"] = body.mac_address
        if "ssid" in fields_set:
            kwargs["ssid"] = body.ssid
        if "vlan_id" in fields_set:
            kwargs["vlan_id"] = body.vlan_id
        if "location" in fields_set:
            kwargs["location"] = body.location
        if "device_type" in fields_set:
            kwargs["device_type"] = body.device_type
        if "management_ip" in fields_set and body.management_ip is not None:
            kwargs["management_ip"] = body.management_ip

        config = ctrl.config_service.update_configuration(device_id, **kwargs)
        return ConfigurationResponse(**asdict(config))

    @app.get("/api/events", response_model=EventListResponse, tags=["Event Logs"])
    def list_events(
        ctrl: ContainerDep,
        device_id: int | None = Query(default=None, ge=1),
        event_type: str | None = Query(default=None, min_length=1, max_length=64),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> EventListResponse:
        """Retrieve newest-first event logs with optional filtering and pagination."""
        events, total = ctrl.event_service.get_events(
            device_id=device_id,
            event_type=event_type.strip() if event_type else None,
            limit=limit,
            offset=offset,
        )
        return EventListResponse(
            events=[EventRecordResponse(**asdict(item)) for item in events],
            total=total,
            limit=limit,
            offset=offset,
        )

    return app
