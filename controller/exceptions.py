"""Custom exceptions for the Wireless Controller IPAM module."""


class IPAMError(Exception):
    """Base exception for all IP Address Management (IPAM) errors."""


class InvalidIPAddressError(IPAMError):
    """Raised when an IPv4 address is malformed or unsupported."""


class InvalidNetworkRangeError(IPAMError):
    """Raised when a network CIDR is invalid, IPv6, or lacks usable hosts."""


class InvalidPoolConfigurationError(IPAMError):
    """Raised when pool start/end boundaries are invalid for the subnet."""


class DeviceNotFoundError(IPAMError):
    """Raised when the requested device does not exist in the database."""


class DuplicateAllocationError(IPAMError):
    """Raised when an allocation violates active uniqueness constraints."""


class DeviceAlreadyAllocatedError(DuplicateAllocationError):
    """Raised when a device already holds an active IP allocation."""


class IPPoolExhaustedError(IPAMError):
    """Raised when no available IP addresses remain in the pool."""


class NoActiveAllocationError(IPAMError):
    """Raised when attempting to release an IP for a device with no active IP."""


class IPAMDatabaseError(IPAMError):
    """Raised when an unexpected database failure occurs during IPAM operations."""
