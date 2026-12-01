"""Home Assistant runtime coverage for fan proxies."""

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature, FanService
from homeassistant.components.fan.const import DATA_COMPONENT
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN

_POWER = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
_VARIABLE = _POWER | FanEntityFeature.SET_SPEED | FanEntityFeature.PRESET_MODE
_INITIAL_SPEED = 33
_UPDATED_SPEED = 67


class BackingFan(FanEntity):
    """A controllable backing fan with configurable capabilities."""

    _attr_should_poll = False
    _attr_speed_count = 3

    def __init__(self, entity_id: str, features: FanEntityFeature) -> None:
        """Initialize the backing fan."""
        self.entity_id = entity_id
        self._attr_supported_features = features
        self._attr_percentage = _INITIAL_SPEED
        self._attr_preset_modes = ["quiet", "boost"]
        self.running = False

    @property
    def is_on(self) -> bool:
        """Return whether the fan is running."""
        return self.running

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **_kwargs: Any,
    ) -> None:
        """Turn on and apply any requested settings."""
        self.running = True
        if percentage is not None:
            self._attr_percentage = percentage
        self._attr_preset_mode = preset_mode
        self.async_write_ha_state()

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn off the backing fan."""
        self.running = False
        self.async_write_ha_state()

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the backing speed."""
        self._attr_percentage = percentage
        self.async_write_ha_state()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the backing preset."""
        self._attr_preset_mode = preset_mode
        self.async_write_ha_state()


async def test_fan_proxy_commands_and_capabilities_after_rebind(
    hass: HomeAssistant,
) -> None:
    """Forward commands and replace capabilities without changing proxy identity."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    device = await entry.runtime_data.async_create()
    backing = BackingFan("fan.variable", _VARIABLE | FanEntityFeature.OSCILLATE)
    replacement = BackingFan("fan.basic", _POWER)
    await hass.data[DATA_COMPONENT].async_add_entities([backing, replacement])
    proxy = await entry.runtime_data.async_create_proxy(
        device.id,
        platform="fan",
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    proxy_id = registry.async_get_entity_id("fan", DOMAIN, proxy.id)
    assert proxy_id is not None

    async def command(service: FanService, **data: object) -> None:
        await hass.services.async_call(
            "fan", service, {**data, ATTR_ENTITY_ID: proxy_id}, blocking=True
        )
        await hass.async_block_till_done()

    initial = hass.states.get(proxy_id)
    assert initial is not None
    assert initial.attributes[ATTR_SUPPORTED_FEATURES] == _VARIABLE
    assert initial.attributes["percentage_step"] == backing.percentage_step
    assert initial.attributes["preset_modes"] == ["quiet", "boost"]
    await command(FanService.TURN_ON, percentage=_UPDATED_SPEED, preset_mode="boost")
    assert backing.percentage == _UPDATED_SPEED
    assert backing.preset_mode == "boost"
    await command(FanService.SET_PERCENTAGE, percentage=_INITIAL_SPEED)
    await command(FanService.SET_PRESET_MODE, preset_mode="quiet")
    updated = hass.states.get(proxy_id)
    assert updated is not None
    assert updated.state == STATE_ON
    assert updated.attributes["percentage"] == backing.percentage == _INITIAL_SPEED
    assert updated.attributes["preset_mode"] == backing.preset_mode == "quiet"
    await command(FanService.TURN_OFF)

    await entry.runtime_data.async_rebind_proxy(
        proxy.id,
        backing_entity_id=replacement.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("fan", DOMAIN, proxy.id) == proxy_id
    rebound = hass.states.get(proxy_id)
    assert rebound is not None
    assert rebound.attributes[ATTR_SUPPORTED_FEATURES] == _POWER
    assert "percentage" not in rebound.attributes
    assert "preset_modes" not in rebound.attributes

    await command(FanService.TURN_ON)
    assert replacement.is_on
    assert not backing.is_on
    hass.states.async_remove(replacement.entity_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
