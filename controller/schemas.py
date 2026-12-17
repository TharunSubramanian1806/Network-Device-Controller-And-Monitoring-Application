"""Pydantic request and response schemas for the Wireless Controller REST API."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorResponseModel(BaseModel):
    """Consistent error payload returned across all controller endpoints."""

    error: str
    message: str
    details: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    """Controller health check payload."""

    status: str
    database: str
    health_monitor: str
    total_devices: int


class DeviceOnboardRequest(BaseModel):
    """Request payload for onboarding a device via its management IP."""

    management_ip: str = Field(
        ...,
        min_length=1,
        max_length=253,
        examples=["172.28.0.11"],
    )
    grpc_port: int | None = Field(
        default=None,
        ge=1,
        le=65535,
        examples=[50051],
    )


class DeviceUpdateRequest(BaseModel):
    """Request payload for updating editable device details (IP is immutable)."""

    device_name: str | None = Field(default=None, min_length=1, max_length=64)
    mac_address: str | None = Field(default=None, max_length=32)
    location: str | None = Field(default=None, max_length=128)
    device_type: str | None = Field(default=None, max_length=64)
    management_ip: str | None = Field(default=None)


class DeviceResponse(BaseModel):
    """Detailed representation of an onboarded AP device."""

    device_id: int
    device_uid: str | None
    device_name: str
    management_ip: str | None
    grpc_port: int
    mac_address: str | None
    location: str | None
    device_type: str | None
    container_id: str | None
    status: str
    consecutive_failures: int
    last_heartbeat: str | None
    sync_status: str
    desired_version: int
    applied_version: int
    created_at: str | None


class DeviceListResponse(BaseModel):
    """List wrapper for registered AP devices."""

    devices: list[DeviceResponse]
    total: int


class DeviceDeleteResponse(BaseModel):
    """Confirmation payload after deleting an AP device."""

    message: str
    device_id: int


class DeviceStatusResponse(BaseModel):
    """Device operational health status and failure count."""

    device_id: int
    device_name: str
    status: str
    consecutive_failures: int
    last_heartbeat: str | None
    last_status_change: str | None


class StatusHistoryItemResponse(BaseModel):
    """Single status transition history record."""

    history_id: int
    device_id: int
    previous_status: str | None
    new_status: str
    reason: str | None
    recorded_at: str | None


class DeviceHistoryResponse(BaseModel):
    """Paginated device status history response."""

    device_id: int
    history: list[StatusHistoryItemResponse]
    total: int
    limit: int
    offset: int


class MonitoringSummaryResponse(BaseModel):
    """Aggregate health and configuration sync summary across all devices."""

    total_devices: int
    online: int
    offline: int
    unknown: int
    synced: int
    out_of_sync: int
    device_unreachable: int


class ConfigurationUpdateRequest(BaseModel):
    """Request payload for updating and pushing AP configuration."""

    device_name: str | None = Field(default=None, min_length=1, max_length=64)
    mac_address: str | None = Field(default=None, max_length=32)
    ssid: str | None = Field(default=None, max_length=32, examples=["Campus-WLAN"])
    vlan_id: int | None = Field(default=None, ge=1, le=4094, examples=[100])
    location: str | None = Field(default=None, max_length=128, examples=["Building-A"])
    device_type: str | None = Field(default=None, max_length=64, examples=["WiFi6-AP"])
    management_ip: str | None = Field(default=None)


class LiveDeviceConfigResponse(BaseModel):
    """Configuration currently persisted inside the remote device's SQLite DB."""

    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None


class ConfigurationResponse(BaseModel):
    """Controller desired configuration, persistent sync status, and live view."""

    config_id: int
    device_id: int
    device_name: str
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None
    desired_version: int
    applied_version: int
    sync_status: str
    last_sync_error: str | None
    last_synced_at: str | None
    updated_at: str | None
    live_reachable: bool | None = None
    live_config_version: int | None = None
    live_updated_at: str | None = None
    live_configuration: LiveDeviceConfigResponse | None = None


class EventRecordResponse(BaseModel):
    """Single event log entry."""

    event_id: int
    device_id: int | None
    event_type: str
    message: str
    created_at: str | None


class EventListResponse(BaseModel):
    """Paginated event log list response."""

    events: list[EventRecordResponse]
    total: int
    limit: int
    offset: int
