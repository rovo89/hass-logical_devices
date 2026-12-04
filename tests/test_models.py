"""Tests for persistent Logical Devices models."""

import pytest

from custom_components.logical_devices.models import (
    IntegrationData,
    InvalidStoredDataError,
    LogicalDevice,
    ProxyDefinition,
)


def test_storage_round_trip() -> None:
    """Stored definitions round-trip without losing identity."""
    data = IntegrationData(
        logical_devices=(LogicalDevice("stable-id"),),
        proxies=(
            ProxyDefinition(
                id="stable-proxy-id",
                logical_device_id="stable-id",
                platform="switch",
                backing_entity_id="switch.sonoff_relay",
                backing_entity_registry_id="registry-id",
            ),
        ),
    )

    assert IntegrationData.from_dict(data.as_dict()) == data


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"logical_devices": "not-a-list"},
        {"logical_devices": [], "proxies": "not-a-list"},
        {"logical_devices": [{"id": ""}]},
        {
            "logical_devices": [
                {"id": "duplicate"},
                {"id": "duplicate"},
            ]
        },
        {
            "logical_devices": [{"id": "device"}],
            "proxies": [
                {
                    "id": "proxy",
                    "logical_device_id": "missing-device",
                    "platform": "switch",
                    "backing_entity_id": "switch.relay",
                }
            ],
        },
    ],
)
def test_invalid_storage_is_rejected(value: object) -> None:
    """Malformed persistence fails explicitly instead of corrupting state."""
    with pytest.raises(InvalidStoredDataError):
        IntegrationData.from_dict(value)


def _stored_proxy(**changes: object) -> dict[str, object]:
    """Return a stored proxy definition with selected fields replaced."""
    return {
        "logical_devices": [{"id": "device"}],
        "proxies": [
            {
                "id": "proxy",
                "logical_device_id": "device",
                "platform": "switch",
                "backing_entity_id": "switch.relay",
                **changes,
            }
        ],
    }


def test_legacy_proxy_definitions_load_as_bound() -> None:
    """Definitions stored before unbinding existed stay bound to their source."""
    (proxy,) = IntegrationData.from_dict(_stored_proxy()).proxies

    assert proxy.bound is True


def test_unbound_proxy_round_trips_with_its_last_reference() -> None:
    """An unbound proxy keeps its last backing reference."""
    proxy = ProxyDefinition(
        id="proxy",
        logical_device_id="device",
        platform="switch",
        backing_entity_id="switch.relay",
        bound=False,
    )

    assert ProxyDefinition.from_dict(proxy.as_dict()) == proxy


@pytest.mark.parametrize(
    "changes",
    [
        {"bound": "false"},
        {"bound": None},
        {"bound": 0},
    ],
)
def test_invalid_binding_state_is_rejected(changes: dict[str, object]) -> None:
    """A malformed bound flag fails explicitly."""
    with pytest.raises(InvalidStoredDataError):
        IntegrationData.from_dict(_stored_proxy(**changes))


def test_legacy_proxy_definitions_mirror_first_generation() -> None:
    """Older definitions start at generation zero and mirror their backing."""
    (proxy,) = IntegrationData.from_dict(_stored_proxy()).proxies

    assert proxy.binding_generation == 0
    assert proxy.running_total is False
    assert proxy.running_total_unit is None


def test_running_total_proxy_round_trips() -> None:
    """A running-total sensor proxy keeps its mode, unit, and generation."""
    proxy = ProxyDefinition(
        id="proxy",
        logical_device_id="device",
        platform="sensor",
        backing_entity_id="sensor.meter",
        binding_generation=4,
        running_total=True,
        running_total_unit="kWh",
    )

    assert ProxyDefinition.from_dict(proxy.as_dict()) == proxy


@pytest.mark.parametrize(
    "changes",
    [
        {"binding_generation": -1},
        {"binding_generation": True},
        {"binding_generation": "1"},
        {"running_total": "yes"},
        {"running_total": True, "running_total_unit": "kWh"},
        {"running_total_unit": "kWh"},
    ],
)
def test_invalid_switch_proxy_modes_are_rejected(changes: dict[str, object]) -> None:
    """Malformed generations and running totals on switches fail explicitly."""
    with pytest.raises(InvalidStoredDataError):
        IntegrationData.from_dict(_stored_proxy(**changes))


@pytest.mark.parametrize(
    "unit",
    [None, "", 5],
)
def test_running_total_requires_a_unit(unit: object) -> None:
    """A running-total sensor proxy must store its unit."""
    stored = _stored_proxy(
        platform="sensor",
        backing_entity_id="sensor.meter",
        running_total=True,
        running_total_unit=unit,
    )
    with pytest.raises(InvalidStoredDataError):
        IntegrationData.from_dict(stored)
