"""Unit tests for IPv4 pool configuration, validation, and IP selection."""

import pytest

from controller.exceptions import (
    InvalidIPAddressError,
    InvalidNetworkRangeError,
    InvalidPoolConfigurationError,
    IPPoolExhaustedError,
)
from controller.ip_pool import IPPool


def test_valid_ipv4_network_excludes_network_and_broadcast() -> None:
    """Default pool range covers all usable hosts and excludes network/broadcast."""
    pool = IPPool("192.168.10.0/24")

    assert pool.network_cidr == "192.168.10.0/24"
    assert pool.start_ip == "192.168.10.1"
    assert pool.end_ip == "192.168.10.254"
    assert pool.size == 254

    usable = pool.usable_ips()
    assert len(usable) == 254
    assert usable[0] == "192.168.10.1"
    assert usable[-1] == "192.168.10.254"
    assert pool.contains("192.168.10.0") is False
    assert pool.contains("192.168.10.255") is False


def test_valid_custom_allocation_range_and_boundaries() -> None:
    """Custom sub-range bounds are inclusive and reject addresses outside range."""
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.100", end_ip="192.168.10.150")

    assert pool.size == 51
    assert pool.contains("192.168.10.99") is False
    assert pool.contains("192.168.10.100") is True
    assert pool.contains("192.168.10.150") is True
    assert pool.contains("192.168.10.151") is False


def test_valid_slash_30_minimum_usable_subnet() -> None:
    """A /30 subnet provides exactly two usable host addresses."""
    pool = IPPool("10.0.0.0/30")
    assert pool.usable_ips() == ["10.0.0.1", "10.0.0.2"]


def test_single_address_pool_range() -> None:
    """A pool where start_ip equals end_ip yields a single usable IP."""
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.100", end_ip="192.168.10.100")
    assert pool.usable_ips() == ["192.168.10.100"]


@pytest.mark.parametrize(
    "bad_cidr",
    [
        "",
        "   ",
        "not-a-network",
        "192.168.10.5/24",
        "2001:db8::/64",
        "192.168.10.0/31",
        "192.168.10.1/32",
    ],
)
def test_reject_invalid_networks_ipv6_and_slash_31_32(bad_cidr: str) -> None:
    """Invalid CIDRs, host-bit CIDRs, IPv6, /31, and /32 networks are rejected."""
    with pytest.raises(InvalidNetworkRangeError):
        IPPool(bad_cidr)


@pytest.mark.parametrize(
    "start_ip,end_ip",
    [
        ("999.168.10.1", "192.168.10.10"),
        ("192.168.10.1", "2001:db8::1"),
        ("bad-ip", None),
    ],
)
def test_reject_invalid_ip_addresses_in_range(
    start_ip: str | None,
    end_ip: str | None,
) -> None:
    """Malformed or IPv6 boundary addresses raise InvalidIPAddressError."""
    with pytest.raises(InvalidIPAddressError):
        IPPool("192.168.10.0/24", start_ip=start_ip, end_ip=end_ip)


@pytest.mark.parametrize(
    "start_ip,end_ip",
    [
        ("192.168.10.150", "192.168.10.100"),
        ("192.168.11.1", "192.168.11.10"),
        ("192.168.10.10", "192.168.11.10"),
        ("192.168.10.0", "192.168.10.10"),
        ("192.168.10.10", "192.168.10.255"),
    ],
)
def test_reject_invalid_range_bounds_and_network_broadcast(
    start_ip: str,
    end_ip: str,
) -> None:
    """Reversed, out-of-subnet, or network/broadcast bounds raise InvalidPoolConfigurationError."""
    with pytest.raises(InvalidPoolConfigurationError):
        IPPool("192.168.10.0/24", start_ip=start_ip, end_ip=end_ip)


def test_contains_rejects_invalid_ip_string() -> None:
    """contains() validates IPv4 syntax and rejects IPv6 or malformed strings."""
    pool = IPPool("192.168.10.0/24")
    with pytest.raises(InvalidIPAddressError):
        pool.contains("2001:db8::1")


def test_available_ips_and_lowest_available_selection() -> None:
    """Pool deterministically selects the lowest available IPv4 address."""
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.100", end_ip="192.168.10.103")

    assert pool.available_ips([]) == [
        "192.168.10.100",
        "192.168.10.101",
        "192.168.10.102",
        "192.168.10.103",
    ]
    assert pool.next_available_ip([]) == "192.168.10.100"

    # Simulated gap after .101 is released while .100 and .102 remain allocated.
    allocated = ["192.168.10.102", "192.168.10.100", "10.0.0.5"]
    assert pool.available_ips(allocated) == ["192.168.10.101", "192.168.10.103"]
    assert pool.next_available_ip(allocated) == "192.168.10.101"


def test_next_available_ip_raises_when_pool_exhausted() -> None:
    """Exhausted pool raises IPPoolExhaustedError."""
    pool = IPPool("192.168.10.0/24", start_ip="192.168.10.100", end_ip="192.168.10.101")

    with pytest.raises(IPPoolExhaustedError):
        pool.next_available_ip(["192.168.10.100", "192.168.10.101"])


def test_reject_oversized_subnet_against_default_limit() -> None:
    """Subnets larger than DEFAULT_MAX_POOL_SIZE raise InvalidPoolConfigurationError."""
    with pytest.raises(InvalidPoolConfigurationError):
        IPPool("10.0.0.0/16")


def test_configurable_max_pool_size_enforced_at_boundary() -> None:
    """Custom max_pool_size allows exact boundary and rejects exceeding ranges."""
    pool = IPPool(
        "192.168.10.0/24",
        start_ip="192.168.10.100",
        end_ip="192.168.10.109",
        max_pool_size=10,
    )
    assert pool.max_pool_size == 10
    assert pool.size == 10

    with pytest.raises(InvalidPoolConfigurationError):
        IPPool(
            "192.168.10.0/24",
            start_ip="192.168.10.100",
            end_ip="192.168.10.110",
            max_pool_size=10,
        )

    with pytest.raises(InvalidPoolConfigurationError):
        IPPool("192.168.10.0/24", max_pool_size=10)


@pytest.mark.parametrize("bad_limit", [0, -5, True])
def test_reject_invalid_max_pool_size(bad_limit: int) -> None:
    """Non-positive or boolean max_pool_size values raise InvalidPoolConfigurationError."""
    with pytest.raises(InvalidPoolConfigurationError):
        IPPool("192.168.10.0/24", max_pool_size=bad_limit)
