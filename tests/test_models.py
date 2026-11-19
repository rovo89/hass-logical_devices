"""Tests for persistent Logical Devices models."""

import pytest

from custom_components.logical_devices.models import (
    IntegrationData,
    InvalidStoredDataError,
    LogicalDevice,
)


def test_storage_round_trip() -> None:
    """Stored definitions round-trip without losing identity or area."""
    data = IntegrationData(
        logical_devices=(LogicalDevice("stable-id", "Water Pump", "utility"),)
    )

    assert IntegrationData.from_dict(data.as_dict()) == data


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"logical_devices": "not-a-list"},
        {"logical_devices": [{"id": "", "name": "Pump"}]},
        {"logical_devices": [{"id": "id", "name": ""}]},
        {
            "logical_devices": [
                {"id": "duplicate", "name": "One"},
                {"id": "duplicate", "name": "Two"},
            ]
        },
    ],
)
def test_invalid_storage_is_rejected(value: object) -> None:
    """Malformed persistence fails explicitly instead of corrupting state."""
    with pytest.raises(InvalidStoredDataError):
        IntegrationData.from_dict(value)
