"""Tests for live number proxy entities."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock, patch

import pytest
from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
    NumberDeviceClass,
    NumberMode,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity

from custom_components.logical_devices.models import ProxyDefinition
from custom_components.logical_devices.number import (
    LogicalDeviceNumber,
    async_setup_entry,
)

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from custom_components.logical_devices import LogicalDevicesConfigEntry
    from custom_components.logical_devices.manager import LogicalDeviceManager

EXPECTED_UPDATE_COUNT = 2
INITIAL_VALUE = 4
MAX_VALUE = 10
UPDATED_VALUE = 8


@dataclass
class FakeRegistryEntry:
    """Minimal registry entry used by number rename tests."""

    entity_id: str
    entity_name: str = "Level"
    device_id: str | None = None


class FakeEntityRegistry:
    """Minimal mutable entity registry used by number rename tests."""

    def __init__(self, entry: FakeRegistryEntry | None = None) -> None:
        """Initialize the fake registry."""
        self.entry = entry

    def async_get(self, _entity_registry_id: str) -> FakeRegistryEntry | None:
        """Return the configured entry."""
        return self.entry


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


def _definition(**changes: str | None) -> ProxyDefinition:
    """Create a number proxy definition."""
    values: dict[str, str | None] = {
        "id": "number-proxy-id",
        "logical_device_id": "logical-device-id",
        "platform": "number",
        "backing_entity_id": "number.source",
        "backing_entity_registry_id": None,
    }
    values.update(changes)
    return ProxyDefinition.from_dict(values)


async def _add_entity(hass: HomeAssistant, entity: LogicalDeviceNumber) -> Mock:
    """Attach an entity enough to exercise its runtime lifecycle."""
    entity.hass = hass
    entity.entity_id = "number.level"
    write_state = Mock()
    object.__setattr__(entity, "async_write_ha_state", write_state)
    await entity.async_added_to_hass()
    return write_state


async def test_setup_adds_only_persisted_number_proxies(tmp_path: Path) -> None:
    """Platform setup creates entities only for number definitions."""
    hass = _hass(tmp_path)
    number_proxy = _definition()
    sensor_proxy = _definition(
        id="sensor-id",
        platform="sensor",
        backing_entity_id="sensor.source",
    )
    manager = cast(
        "LogicalDeviceManager",
        Mock(proxies=(number_proxy, sensor_proxy)),
    )
    entry = cast("LogicalDevicesConfigEntry", Mock(runtime_data=manager))
    added: list[Entity] = []
    add_entities = Mock(side_effect=added.extend)

    await async_setup_entry(
        hass,
        entry,
        cast("AddEntitiesCallback", add_entities),
    )

    assert len(added) == 1
    assert isinstance(added[0], LogicalDeviceNumber)
    assert added[0].unique_id == "number-proxy-id"
    assert added[0].device_info is not None
    assert added[0].device_info["identifiers"] == {
        ("logical_devices", "logical-device-id")
    }


async def test_number_mirrors_backing_state_and_metadata(tmp_path: Path) -> None:
    """A live proxy mirrors value, range, presentation, and availability."""
    hass = _hass(tmp_path)
    hass.states.async_set(
        "number.source",
        str(INITIAL_VALUE),
        {
            "min": 1,
            "max": MAX_VALUE,
            "step": 1,
            "mode": "slider",
            "device_class": "temperature",
            "unit_of_measurement": "°C",
        },
    )
    entity = LogicalDeviceNumber(hass, _definition())

    write_state = await _add_entity(hass, entity)

    assert entity.available
    assert entity.native_value == INITIAL_VALUE
    assert entity.native_min_value == 1
    assert entity.native_max_value == MAX_VALUE
    assert entity.native_step == 1
    assert entity.mode is NumberMode.SLIDER
    assert entity.device_class is NumberDeviceClass.TEMPERATURE
    assert entity.native_unit_of_measurement == "°C"
    write_state.assert_called_once_with()

    hass.states.async_set(
        "number.source",
        str(UPDATED_VALUE),
        {"min": 1, "max": MAX_VALUE, "step": 1},
    )
    await hass.async_block_till_done()

    assert entity.native_value == UPDATED_VALUE
    assert write_state.call_count == EXPECTED_UPDATE_COUNT


@pytest.mark.parametrize("state", [STATE_UNAVAILABLE, "unknown", "not-a-number"])
async def test_number_is_unavailable_without_valid_backing_value(
    tmp_path: Path,
    state: str,
) -> None:
    """Missing, unavailable, unknown, and malformed values are unavailable."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceNumber(hass, _definition())
    await _add_entity(hass, entity)

    assert not entity.available
    assert entity.native_value is None

    hass.states.async_set("number.source", state)
    await hass.async_block_till_done()

    assert not entity.available
    assert entity.native_value is None


async def test_number_forwards_set_value_command(tmp_path: Path) -> None:
    """Proxy value commands call the backing number service."""
    hass = _hass(tmp_path)
    hass.states.async_set("number.source", "1")
    calls: list[tuple[str, float]] = []

    async def record_call(call: ServiceCall) -> None:
        calls.append((call.data[ATTR_ENTITY_ID], call.data[ATTR_VALUE]))

    hass.services.async_register(NUMBER_DOMAIN, SERVICE_SET_VALUE, record_call)
    entity = LogicalDeviceNumber(hass, _definition())
    await _add_entity(hass, entity)

    await entity.async_set_native_value(7)

    assert calls == [("number.source", 7)]


async def test_number_command_follows_registry_rename(tmp_path: Path) -> None:
    """Commands target the renamed backing number resolved by registry identity."""
    hass = _hass(tmp_path)
    registry = FakeEntityRegistry(FakeRegistryEntry("number.old_name"))
    hass.states.async_set("number.old_name", "1")
    hass.states.async_set("number.new_name", "1")
    targets: list[str] = []

    async def record_call(call: ServiceCall) -> None:
        targets.append(call.data[ATTR_ENTITY_ID])

    hass.services.async_register(NUMBER_DOMAIN, SERVICE_SET_VALUE, record_call)
    with patch.object(er, "async_get", return_value=registry):
        entity = LogicalDeviceNumber(
            hass,
            _definition(backing_entity_registry_id="registry-id"),
        )
        await _add_entity(hass, entity)
        registry.entry = FakeRegistryEntry("number.new_name")
        event_data: er.EventEntityRegistryUpdatedData = {
            "action": "update",
            "entity_id": "number.new_name",
            "old_entity_id": "number.old_name",
            "changes": {"entity_id": "number.old_name"},
        }
        hass.bus.async_fire_internal(er.EVENT_ENTITY_REGISTRY_UPDATED, event_data)
        await hass.async_block_till_done()

        await entity.async_set_native_value(6)

    assert targets == ["number.new_name"]


async def test_number_command_fails_when_backing_entity_is_missing(
    tmp_path: Path,
) -> None:
    """A command reports a clear error when no backing state exists."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceNumber(hass, _definition())
    await _add_entity(hass, entity)

    with pytest.raises(HomeAssistantError, match="Backing number is missing"):
        await entity.async_set_native_value(5)


async def test_removal_stops_backing_updates(tmp_path: Path) -> None:
    """Removing a proxy entity releases its backing subscriptions."""
    hass = _hass(tmp_path)
    hass.states.async_set("number.source", "1")
    entity = LogicalDeviceNumber(hass, _definition())
    write_state = await _add_entity(hass, entity)

    await entity.async_remove()
    write_count = write_state.call_count
    hass.states.async_set("number.source", "2")
    await hass.async_block_till_done()

    assert write_state.call_count == write_count
