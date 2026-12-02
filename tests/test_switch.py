"""Tests for live switch proxy entities."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock, patch

import pytest
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity

from custom_components.logical_devices import PLATFORMS
from custom_components.logical_devices.models import ProxyDefinition
from custom_components.logical_devices.switch import (
    LogicalDeviceSwitch,
    async_setup_entry,
)

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from custom_components.logical_devices import LogicalDevicesConfigEntry
    from custom_components.logical_devices.manager import LogicalDeviceManager

EXPECTED_UPDATE_COUNT = 2


@dataclass
class FakeRegistryEntry:
    """Minimal registry entry used by switch rename tests."""

    entity_id: str
    entity_name: str = "Source"
    device_id: str | None = None


class FakeEntityRegistry:
    """Minimal mutable entity registry used by switch rename tests."""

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
    """Create a switch proxy definition."""
    values: dict[str, str | None] = {
        "id": "switch-proxy-id",
        "logical_device_id": "logical-device-id",
        "platform": "switch",
        "backing_entity_id": "switch.source",
        "backing_entity_registry_id": None,
    }
    values.update(changes)
    return ProxyDefinition.from_dict(values)


async def _add_entity(hass: HomeAssistant, entity: LogicalDeviceSwitch) -> Mock:
    """Attach an entity enough to exercise its runtime lifecycle."""
    entity.hass = hass
    entity.entity_id = "switch.pump"
    write_state = Mock()
    object.__setattr__(entity, "async_write_ha_state", write_state)
    await entity.async_added_to_hass()
    return write_state


async def test_setup_adds_only_persisted_switch_proxies(tmp_path: Path) -> None:
    """Platform setup creates entities only for switch definitions."""
    hass = _hass(tmp_path)
    switch_proxy = _definition()
    sensor_proxy = _definition(
        id="sensor-id",
        platform="sensor",
        backing_entity_id="sensor.source",
    )
    manager = cast(
        "LogicalDeviceManager",
        Mock(proxies=(switch_proxy, sensor_proxy)),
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
    assert isinstance(added[0], LogicalDeviceSwitch)
    assert added[0].unique_id == "switch-proxy-id"
    assert added[0].device_info is not None
    assert added[0].device_info["identifiers"] == {
        ("logical_devices", "logical-device-id")
    }


async def test_switch_mirrors_backing_state(tmp_path: Path) -> None:
    """A live proxy mirrors on/off state and availability."""
    hass = _hass(tmp_path)
    hass.states.async_set("switch.source", STATE_OFF)
    entity = LogicalDeviceSwitch(hass, _definition())

    write_state = await _add_entity(hass, entity)

    assert entity.available
    initial_is_on = entity.is_on
    assert initial_is_on is False
    write_state.assert_called_once_with()

    hass.states.async_set("switch.source", STATE_ON)
    await hass.async_block_till_done()

    updated_is_on = entity.is_on
    assert updated_is_on is True
    assert write_state.call_count == EXPECTED_UPDATE_COUNT


async def test_switch_is_unavailable_for_missing_or_unavailable_source(
    tmp_path: Path,
) -> None:
    """Missing and explicitly unavailable backing switches are unavailable."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceSwitch(hass, _definition())

    await _add_entity(hass, entity)

    missing_available = entity.available
    assert not missing_available
    missing_is_on = entity.is_on
    assert missing_is_on is None

    hass.states.async_set("switch.source", STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    unavailable_available = entity.available
    assert not unavailable_available
    unavailable_is_on = entity.is_on
    assert unavailable_is_on is None


async def test_switch_forwards_on_and_off_commands(tmp_path: Path) -> None:
    """Proxy commands call the corresponding backing-switch services."""
    hass = _hass(tmp_path)
    hass.states.async_set("switch.source", STATE_OFF)
    calls: list[tuple[str, str]] = []

    async def record_call(call: ServiceCall) -> None:
        calls.append((call.service, call.data[ATTR_ENTITY_ID]))

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_ON, record_call)
    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_OFF, record_call)
    entity = LogicalDeviceSwitch(hass, _definition())
    await _add_entity(hass, entity)

    await entity.async_turn_on()
    await entity.async_turn_off()

    assert calls == [
        (SERVICE_TURN_ON, "switch.source"),
        (SERVICE_TURN_OFF, "switch.source"),
    ]


async def test_switch_commands_follow_registry_rename(tmp_path: Path) -> None:
    """Commands target the renamed backing entity resolved by registry identity."""
    hass = _hass(tmp_path)
    registry = FakeEntityRegistry(FakeRegistryEntry("switch.old_name"))
    hass.states.async_set("switch.old_name", STATE_OFF)
    hass.states.async_set("switch.new_name", STATE_OFF)
    targets: list[str] = []

    async def record_call(call: ServiceCall) -> None:
        targets.append(call.data[ATTR_ENTITY_ID])

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_ON, record_call)
    with patch.object(er, "async_get", return_value=registry):
        entity = LogicalDeviceSwitch(
            hass,
            _definition(backing_entity_registry_id="registry-id"),
        )
        await _add_entity(hass, entity)
        registry.entry = FakeRegistryEntry("switch.new_name")
        event_data: er.EventEntityRegistryUpdatedData = {
            "action": "update",
            "entity_id": "switch.new_name",
            "old_entity_id": "switch.old_name",
            "changes": {"entity_id": "switch.old_name"},
        }
        hass.bus.async_fire_internal(er.EVENT_ENTITY_REGISTRY_UPDATED, event_data)
        await hass.async_block_till_done()

        await entity.async_turn_on()

    assert targets == ["switch.new_name"]


async def test_switch_command_fails_when_backing_entity_is_missing(
    tmp_path: Path,
) -> None:
    """A command reports a clear error when no backing state exists."""
    hass = _hass(tmp_path)
    entity = LogicalDeviceSwitch(hass, _definition())
    await _add_entity(hass, entity)

    with pytest.raises(HomeAssistantError, match="Backing switch is missing"):
        await entity.async_turn_on()


async def test_removal_stops_backing_updates(tmp_path: Path) -> None:
    """Removing a proxy entity releases its backing subscriptions."""
    hass = _hass(tmp_path)
    hass.states.async_set("switch.source", STATE_OFF)
    entity = LogicalDeviceSwitch(hass, _definition())
    write_state = await _add_entity(hass, entity)

    await entity.async_remove()
    write_count = write_state.call_count
    hass.states.async_set("switch.source", STATE_ON)
    await hass.async_block_till_done()

    assert write_state.call_count == write_count


def test_all_initial_proxy_platforms_are_forwarded() -> None:
    """Config entry setup forwards all initial proxy platforms."""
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
