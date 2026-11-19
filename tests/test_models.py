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
                name="Pump Relay",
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
                    "name": "Relay",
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
