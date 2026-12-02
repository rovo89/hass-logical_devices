"""Tests for live sensor proxy entities."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock, patch

from homeassistant.components.sensor import (
    ATTR_OPTIONS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity

from custom_components.logical_devices import PLATFORMS
from custom_components.logical_devices.models import ProxyDefinition
from custom_components.logical_devices.sensor import (
    LogicalDeviceSensor,
    async_setup_entry,
)

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from custom_components.logical_devices import LogicalDevicesConfigEntry
    from custom_components.logical_devices.manager import LogicalDeviceManager

EXPECTED_UPDATE_COUNT = 2
SUGGESTED_DISPLAY_PRECISION = 2
EXPLICIT_DISPLAY_PRECISION = 3


@dataclass
class FakeRegistryEntry:
    """Minimal registry entry carrying sensor display options."""

    options: dict[str, dict[str, object]]


class FakeEntityRegistry:
    """Expose mutable backing sensor registry metadata."""

    def __init__(self, entry: FakeRegistryEntry | None = None) -> None:
        """Initialize the configured entry."""
        self.entry = entry

    def async_get(self, _entity_id: str) -> FakeRegistryEntry | None:
        """Return the configured entry."""
        return self.entry


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


def _definition(**changes: str | None) -> ProxyDefinition:
    """Create a sensor proxy definition."""
    values: dict[str, str | None] = {
        "id": "proxy-id",
        "logical_device_id": "logical-device-id",
        "platform": "sensor",
        "backing_entity_id": "sensor.source",
        "backing_entity_registry_id": None,
    }
    values.update(changes)
    return ProxyDefinition.from_dict(values)


async def _add_entity(hass: HomeAssistant, entity: LogicalDeviceSensor) -> Mock:
    """Attach an entity enough to exercise its runtime lifecycle."""
    entity.hass = hass
    entity.entity_id = "sensor.temperature"
    write_state = Mock()
    object.__setattr__(entity, "async_write_ha_state", write_state)
    await entity.async_added_to_hass()
    return write_state


async def test_setup_adds_only_persisted_sensor_proxies(tmp_path: Path) -> None:
    """Platform setup creates entities only for sensor definitions."""
    hass = _hass(tmp_path)
    sensor_proxy = _definition()
    switch_proxy = _definition(
        id="switch-id",
        platform="switch",
        backing_entity_id="switch.source",
    )
    manager = cast(
        "LogicalDeviceManager",
        Mock(proxies=(sensor_proxy, switch_proxy)),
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
    assert isinstance(added[0], LogicalDeviceSensor)
    assert added[0].unique_id == "proxy-id"
    assert added[0].device_info is not None
    assert added[0].device_info["identifiers"] == {
        ("logical_devices", "logical-device-id")
    }


async def test_sensor_mirrors_backing_state_and_metadata(tmp_path: Path) -> None:
    """A live proxy mirrors state, availability, class, unit, and state class."""
    hass = _hass(tmp_path)
    hass.states.async_set(
        "sensor.source",
        "21.5",
        {
            "device_class": "temperature",
            "unit_of_measurement": "°C",
            "state_class": "measurement",
        },
    )
    entity = LogicalDeviceSensor(hass, _definition())

    write_state = await _add_entity(hass, entity)

    assert entity.available
    assert entity.native_value == "21.5"
    assert entity.device_class is SensorDeviceClass.TEMPERATURE
    assert entity.native_unit_of_measurement == "°C"
    initial_state_class = entity.state_class
    assert initial_state_class is SensorStateClass.MEASUREMENT
    write_state.assert_called_once_with()

    hass.states.async_set(
        "sensor.source",
        "22.0",
        {
            "device_class": "temperature",
            "unit_of_measurement": "°C",
            "state_class": "total",
        },
    )
    await hass.async_block_till_done()

    assert entity.native_value == "22.0"
    updated_state_class = entity.state_class
    assert updated_state_class is SensorStateClass.TOTAL
    assert write_state.call_count == EXPECTED_UPDATE_COUNT


async def test_sensor_ignores_missing_and_invalid_state_class(tmp_path: Path) -> None:
    """Missing or invalid backing state classes are not exposed by the proxy."""
    hass = _hass(tmp_path)
    hass.states.async_set("sensor.source", "1")
    entity = LogicalDeviceSensor(hass, _definition())

    await _add_entity(hass, entity)

    assert entity.state_class is None

    hass.states.async_set("sensor.source", "2", {"state_class": "invalid"})
    await hass.async_block_till_done()

    assert entity.state_class is None


async def test_sensor_mirrors_valid_enum_options(tmp_path: Path) -> None:
    """An enum proxy exposes a copy of its backing sensor's valid options."""
    hass = _hass(tmp_path)
    backing_options = ["bulk", "absorption", "float"]
    hass.states.async_set(
        "sensor.source",
        "bulk",
        {
            "device_class": "enum",
            ATTR_OPTIONS: backing_options,
        },
    )
    entity = LogicalDeviceSensor(hass, _definition())

    await _add_entity(hass, entity)

    assert entity.device_class is SensorDeviceClass.ENUM
    assert entity.options == backing_options
    assert entity.options is not backing_options


async def test_sensor_ignores_invalid_or_non_enum_options(tmp_path: Path) -> None:
    """Malformed options and options on non-enum sensors are not exposed."""
    hass = _hass(tmp_path)
    hass.states.async_set(
        "sensor.source",
        "bulk",
        {
            "device_class": "enum",
            ATTR_OPTIONS: ["bulk", 1],
        },
    )
    entity = LogicalDeviceSensor(hass, _definition())

    await _add_entity(hass, entity)

    assert entity.options is None

    hass.states.async_set(
        "sensor.source",
        "21.5",
        {
            "device_class": "temperature",
            ATTR_OPTIONS: ["21.5"],
        },
    )
    await hass.async_block_till_done()

    assert entity.options is None


async def test_sensor_mirrors_effective_display_precision(tmp_path: Path) -> None:
    """Backing precision is mirrored and explicit precision wins over suggested."""
    hass = _hass(tmp_path)
    registry = FakeEntityRegistry(
        FakeRegistryEntry(
            {"sensor": {"suggested_display_precision": SUGGESTED_DISPLAY_PRECISION}}
        )
    )
    hass.states.async_set("sensor.source", "118.27")
    entity = LogicalDeviceSensor(hass, _definition())

    with patch.object(er, "async_get", return_value=registry):
        write_state = await _add_entity(hass, entity)

        assert entity.suggested_display_precision == SUGGESTED_DISPLAY_PRECISION

        registry.entry = FakeRegistryEntry(
            {
                "sensor": {
                    "display_precision": EXPLICIT_DISPLAY_PRECISION,
                    "suggested_display_precision": 1,
                }
            }
        )
        event_data: er.EventEntityRegistryUpdatedData = {
            "action": "update",
            "entity_id": "sensor.source",
            "changes": {"options": {}},
        }
        hass.bus.async_fire_internal(er.EVENT_ENTITY_REGISTRY_UPDATED, event_data)
        await hass.async_block_till_done()

        assert entity.suggested_display_precision == EXPLICIT_DISPLAY_PRECISION
    assert write_state.call_count == EXPECTED_UPDATE_COUNT


async def test_sensor_ignores_missing_and_invalid_display_precision(
    tmp_path: Path,
) -> None:
    """Missing or malformed backing precision is not exposed by the proxy."""
    hass = _hass(tmp_path)
    hass.states.async_set("sensor.source", "118.27")
    entity = LogicalDeviceSensor(hass, _definition())
    registry = FakeEntityRegistry()

    with patch.object(er, "async_get", return_value=registry):
        await _add_entity(hass, entity)

        assert entity.suggested_display_precision is None

        registry.entry = FakeRegistryEntry(
            {"sensor": {"suggested_display_precision": "invalid"}}
        )
        hass.states.async_set("sensor.source", "118.28")
        await hass.async_block_till_done()

        assert entity.suggested_display_precision is None


async def test_sensor_is_unavailable_for_missing_or_unavailable_source(
    tmp_path: Path,
) -> None:
    """Missing and explicitly unavailable sources make the proxy unavailable."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceSensor(hass, _definition())

    await _add_entity(hass, entity)

    assert not entity.available
    assert entity.native_value is None

    hass.states.async_set("sensor.source", STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    assert not entity.available
    assert entity.native_value is None


async def test_removal_stops_backing_updates(tmp_path: Path) -> None:
    """Removing a proxy entity releases its backing subscriptions."""
    hass = _hass(tmp_path)
    hass.states.async_set("sensor.source", "initial")
    entity = LogicalDeviceSensor(hass, _definition())
    write_state = await _add_entity(hass, entity)

    await entity.async_remove()
    write_count = write_state.call_count
    hass.states.async_set("sensor.source", "ignored")
    await hass.async_block_till_done()

    assert write_state.call_count == write_count


def test_implemented_platforms_are_forwarded() -> None:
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
