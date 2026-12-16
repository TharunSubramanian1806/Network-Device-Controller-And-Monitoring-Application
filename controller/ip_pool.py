"""IPv4 address pool configuration, validation, and availability calculation."""

from collections.abc import Iterable
from ipaddress import AddressValueError, IPv4Address, IPv4Network, NetmaskValueError

from controller.exceptions import (
    InvalidIPAddressError,
    InvalidNetworkRangeError,
    InvalidPoolConfigurationError,
    IPPoolExhaustedError,
)

MAX_USABLE_PREFIX_LENGTH = 30
DEFAULT_MAX_POOL_SIZE = 4096


def _parse_ipv4_network(network_cidr: str) -> IPv4Network:
    """Parse and validate an IPv4 CIDR string, rejecting /31, /32, and IPv6."""
    if not isinstance(network_cidr, str) or not network_cidr.strip():
        raise InvalidNetworkRangeError("Network CIDR must be a non-empty IPv4 string.")

    try:
        network = IPv4Network(network_cidr.strip(), strict=True)
    except (AddressValueError, NetmaskValueError, ValueError) as exc:
        raise InvalidNetworkRangeError(
            f"Invalid IPv4 network CIDR '{network_cidr}': {exc}"
        ) from exc

    if network.prefixlen > MAX_USABLE_PREFIX_LENGTH:
        raise InvalidNetworkRangeError(
            f"Network '{network}' must have prefix length <= {MAX_USABLE_PREFIX_LENGTH} "
            "to provide usable host addresses."
        )
    return network


def _parse_ipv4_address(ip_address: str) -> IPv4Address:
    """Parse and validate an IPv4 address string."""
    if not isinstance(ip_address, str) or not ip_address.strip():
        raise InvalidIPAddressError("IP address must be a non-empty IPv4 string.")

    try:
        return IPv4Address(ip_address.strip())
    except (AddressValueError, ValueError) as exc:
        raise InvalidIPAddressError(
            f"Invalid IPv4 address '{ip_address}': {exc}"
        ) from exc


def _validate_pool_bounds(
    network: IPv4Network,
    start_ip: str | None,
    end_ip: str | None,
) -> tuple[IPv4Address, IPv4Address]:
    """Resolve and validate start and end IPv4 bounds within the given subnet."""
    first_usable = IPv4Address(int(network.network_address) + 1)
    last_usable = IPv4Address(int(network.broadcast_address) - 1)

    start_addr = first_usable if start_ip is None else _parse_ipv4_address(start_ip)
    end_addr = last_usable if end_ip is None else _parse_ipv4_address(end_ip)

    for label, addr in (("start_ip", start_addr), ("end_ip", end_addr)):
        if addr not in network:
            raise InvalidPoolConfigurationError(
                f"{label} '{addr}' is outside network '{network}'."
            )
        if addr == network.network_address or addr == network.broadcast_address:
            raise InvalidPoolConfigurationError(
                f"{label} '{addr}' cannot be the network or broadcast address."
            )

    if start_addr > end_addr:
        raise InvalidPoolConfigurationError(
            f"start_ip '{start_addr}' cannot be greater than end_ip '{end_addr}'."
        )

    return start_addr, end_addr


def _validate_max_pool_size(max_pool_size: int) -> int:
    """Validate that max_pool_size is a positive integer."""
    if (
        isinstance(max_pool_size, bool)
        or not isinstance(max_pool_size, int)
        or max_pool_size < 1
    ):
        raise InvalidPoolConfigurationError(
            "max_pool_size must be a positive integer."
        )
    return max_pool_size


def _validate_pool_size(
    start_addr: IPv4Address,
    end_addr: IPv4Address,
    max_pool_size: int,
) -> None:
    """Ensure the configured pool range does not exceed max_pool_size."""
    pool_size = int(end_addr) - int(start_addr) + 1
    if pool_size > max_pool_size:
        raise InvalidPoolConfigurationError(
            f"Pool size {pool_size} exceeds maximum allowed size {max_pool_size}."
        )


def _parse_allocated_set(allocated_ips: Iterable[str]) -> set[IPv4Address]:
    """Convert an iterable of IPv4 strings into a set of IPv4Address objects."""
    return {_parse_ipv4_address(ip) for ip in allocated_ips}


class IPPool:
    """Logical IPv4 address pool backed by Python's ipaddress library."""

    def __init__(
        self,
        network_cidr: str,
        start_ip: str | None = None,
        end_ip: str | None = None,
        max_pool_size: int = DEFAULT_MAX_POOL_SIZE,
    ) -> None:
        """Initialize and validate an IPv4 pool and optional host sub-range."""
        self._max_pool_size = _validate_max_pool_size(max_pool_size)
        self._network = _parse_ipv4_network(network_cidr)
        self._start_addr, self._end_addr = _validate_pool_bounds(
            self._network,
            start_ip,
            end_ip,
        )
        _validate_pool_size(self._start_addr, self._end_addr, self._max_pool_size)

    @property
    def max_pool_size(self) -> int:
        """Return the configured maximum allowed pool size."""
        return self._max_pool_size

    @property
    def network(self) -> IPv4Network:
        """Return the validated IPv4Network object."""
        return self._network

    @property
    def network_cidr(self) -> str:
        """Return the canonical IPv4 CIDR string."""
        return str(self._network)

    @property
    def start_ip(self) -> str:
        """Return the lowest allocatable IPv4 address in the pool."""
        return str(self._start_addr)

    @property
    def end_ip(self) -> str:
        """Return the highest allocatable IPv4 address in the pool."""
        return str(self._end_addr)

    @property
    def size(self) -> int:
        """Return the total number of usable IP addresses in the pool range."""
        return int(self._end_addr) - int(self._start_addr) + 1

    def usable_ips(self) -> list[str]:
        """Return all usable IPv4 addresses in the pool in ascending order."""
        return [
            str(IPv4Address(ip_int))
            for ip_int in range(int(self._start_addr), int(self._end_addr) + 1)
        ]

    def contains(self, ip_address: str) -> bool:
        """Return True if ip_address falls within the configured pool range."""
        addr = _parse_ipv4_address(ip_address)
        return self._start_addr <= addr <= self._end_addr

    def available_ips(self, allocated_ips: Iterable[str]) -> list[str]:
        """Return pool IPv4 addresses not in allocated_ips in ascending order."""
        allocated_set = _parse_allocated_set(allocated_ips)
        return [
            str(addr)
            for ip_int in range(int(self._start_addr), int(self._end_addr) + 1)
            if (addr := IPv4Address(ip_int)) not in allocated_set
        ]

    def next_available_ip(self, allocated_ips: Iterable[str]) -> str:
        """Return the lowest available IPv4 address or raise IPPoolExhaustedError."""
        allocated_set = _parse_allocated_set(allocated_ips)
        for ip_int in range(int(self._start_addr), int(self._end_addr) + 1):
            candidate = IPv4Address(ip_int)
            if candidate not in allocated_set:
                return str(candidate)

        raise IPPoolExhaustedError(
            f"No available IP addresses left in pool {self.start_ip}-{self.end_ip}."
        )
