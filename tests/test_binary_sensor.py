"""Tests for live binary-sensor proxy entities."""

from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity

from custom_components.logical_devices import PLATFORMS
from custom_components.logical_devices.binary_sensor import (
    LogicalDeviceBinarySensor,
    async_setup_entry,
)
from custom_components.logical_devices.models import ProxyDefinition

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from custom_components.logical_devices import LogicalDevicesConfigEntry
    from custom_components.logical_devices.manager import LogicalDeviceManager

EXPECTED_UPDATE_COUNT = 2


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


def _definition(**changes: str | None) -> ProxyDefinition:
    """Create a binary-sensor proxy definition."""
    values: dict[str, str | None] = {
        "id": "binary-proxy-id",
        "logical_device_id": "logical-device-id",
        "platform": "binary_sensor",
        "backing_entity_id": "binary_sensor.source",
        "backing_entity_registry_id": None,
    }
    values.update(changes)
    return ProxyDefinition.from_dict(values)


async def _add_entity(hass: HomeAssistant, entity: LogicalDeviceBinarySensor) -> Mock:
    """Attach an entity enough to exercise its runtime lifecycle."""
    entity.hass = hass
    entity.entity_id = "binary_sensor.leak"
    write_state = Mock()
    object.__setattr__(entity, "async_write_ha_state", write_state)
    await entity.async_added_to_hass()
    return write_state


async def test_setup_adds_only_persisted_binary_sensor_proxies(
    tmp_path: Path,
) -> None:
    """Platform setup creates entities only for binary-sensor definitions."""
    hass = _hass(tmp_path)
    binary_sensor_proxy = _definition()
    sensor_proxy = _definition(
        id="sensor-id",
        platform="sensor",
        backing_entity_id="sensor.source",
    )
    manager = cast(
        "LogicalDeviceManager",
        Mock(proxies=(binary_sensor_proxy, sensor_proxy)),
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
    assert isinstance(added[0], LogicalDeviceBinarySensor)
    assert added[0].unique_id == "binary-proxy-id"
    assert added[0].device_info is not None
    assert added[0].device_info["identifiers"] == {
        ("logical_devices", "logical-device-id")
    }


async def test_binary_sensor_mirrors_state_and_device_class(tmp_path: Path) -> None:
    """A live proxy mirrors on/off state, availability, and device class."""
    hass = _hass(tmp_path)
    hass.states.async_set(
        "binary_sensor.source",
        STATE_OFF,
        {"device_class": "moisture"},
    )
    entity = LogicalDeviceBinarySensor(hass, _definition())

    write_state = await _add_entity(hass, entity)

    assert entity.available
    initial_is_on = entity.is_on
    assert initial_is_on is False
    assert entity.device_class is BinarySensorDeviceClass.MOISTURE
    write_state.assert_called_once_with()

    hass.states.async_set(
        "binary_sensor.source",
        STATE_ON,
        {"device_class": "moisture"},
    )
    await hass.async_block_till_done()

    updated_is_on = entity.is_on
    assert updated_is_on is True
    assert write_state.call_count == EXPECTED_UPDATE_COUNT


async def test_binary_sensor_handles_missing_unavailable_and_invalid_states(
    tmp_path: Path,
) -> None:
    """Missing, unavailable, and invalid backing states are handled safely."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceBinarySensor(hass, _definition())

    await _add_entity(hass, entity)

    missing_available = entity.available
    assert not missing_available
    missing_is_on = entity.is_on
    assert missing_is_on is None

    hass.states.async_set("binary_sensor.source", STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    unavailable_available = entity.available
    assert not unavailable_available
    unavailable_is_on = entity.is_on
    assert unavailable_is_on is None

    hass.states.async_set("binary_sensor.source", "invalid")
    await hass.async_block_till_done()

    invalid_available = entity.available
    assert invalid_available
    invalid_is_on = entity.is_on
    assert invalid_is_on is None


async def test_invalid_device_class_is_not_mirrored(tmp_path: Path) -> None:
    """An invalid backing device class does not escape into entity metadata."""
    hass = _hass(tmp_path)
    hass.states.async_set(
        "binary_sensor.source",
        STATE_OFF,
        {"device_class": "not-a-device-class"},
    )
    entity = LogicalDeviceBinarySensor(hass, _definition())

    await _add_entity(hass, entity)

    assert entity.device_class is None


async def test_removal_stops_backing_updates(tmp_path: Path) -> None:
    """Removing a proxy entity releases its backing subscriptions."""
    hass = _hass(tmp_path)
    hass.states.async_set("binary_sensor.source", STATE_OFF)
    entity = LogicalDeviceBinarySensor(hass, _definition())
    write_state = await _add_entity(hass, entity)

    await entity.async_remove()
    write_count = write_state.call_count
    hass.states.async_set("binary_sensor.source", STATE_ON)
    await hass.async_block_till_done()

    assert write_state.call_count == write_count


def test_binary_sensor_and_sensor_are_forwarded_platforms() -> None:
    """Config entry setup forwards all implemented proxy platforms."""
    assert PLATFORMS == (
        Platform.BINARY_SENSOR,
        Platform.BUTTON,
        Platform.CLIMATE,
        Platform.COVER,
        Platform.FAN,
        Platform.LIGHT,
        Platform.NUMBER,
        Platform.SELECT,
        Platform.SENSOR,
        Platform.SWITCH,
    )
