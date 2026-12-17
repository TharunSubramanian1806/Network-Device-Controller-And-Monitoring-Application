"""Custom exceptions for the Wireless Controller backend."""


class ControllerError(Exception):
    """Base exception for controller business logic and communication errors."""


class DeviceNotFoundError(ControllerError):
    """Raised when the requested device does not exist in the database."""


class DeviceAlreadyExistsError(ControllerError):
    """Raised when registering a device with a duplicate name or container ID."""


class DeviceValidationError(ControllerError):
    """Raised when device registration parameters fail validation."""


class ConfigurationValidationError(ControllerError):
    """Raised when AP configuration values violate validation rules."""


class ConfigurationNotFoundError(ControllerError):
    """Raised when no stored configuration exists for a registered device."""


class ConfigurationDeliveryError(ControllerError):
    """Raised when delivering or applying configuration on an AP agent fails."""

    def __init__(self, message: str, saved_configuration: object | None = None) -> None:
        super().__init__(message)
        self.saved_configuration = saved_configuration


class GRPCCommunicationError(ControllerError):
    """Raised on gRPC transport or stream protocol errors."""


class DeviceUnreachableError(GRPCCommunicationError):
    """Raised when a device gRPC endpoint cannot be reached or times out."""

    def __init__(self, message: str, saved_configuration: object | None = None) -> None:
        super().__init__(message)
        self.saved_configuration = saved_configuration


class InvalidDeviceResponseError(ControllerError):
    """Raised when a device returns invalid or incomplete onboarding metadata."""


class ImmutableFieldError(ControllerError):
    """Raised when attempting to modify an immutable field such as management_ip."""


class ControllerDatabaseError(ControllerError):
    """Raised when an unexpected database failure occurs in controller services."""
