"""Home Assistant runtime coverage for light proxies."""

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_SUPPORTED_COLOR_MODES,
    ColorMode,
    LightEntity,
)
from homeassistant.components.light.const import DATA_COMPONENT
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN

_BRIGHTNESS = 153
_TEMPERATURE = 3300
_MIN_KELVIN = 2200
_MAX_KELVIN = 5000


class BackingLight(LightEntity):
    """Record the commands delivered through the light domain."""

    _attr_should_poll = False
    _attr_min_color_temp_kelvin = _MIN_KELVIN
    _attr_max_color_temp_kelvin = _MAX_KELVIN

    def __init__(self, entity_id: str, mode: ColorMode) -> None:
        """Create a light with the requested capability."""
        self.entity_id = entity_id
        self._attr_supported_color_modes = {mode}
        self._attr_color_mode = mode
        self._attr_is_on = False
        self.last_turn_on: dict[str, object] | None = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Apply the requested settings."""
        self.last_turn_on = kwargs
        self._attr_is_on = True
        self._attr_brightness = kwargs.get(ATTR_BRIGHTNESS)
        self._attr_color_temp_kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        self.async_write_ha_state()

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn off the light."""
        self._attr_is_on = False
        self.async_write_ha_state()


async def test_light_proxy_commands_and_rebind(hass: HomeAssistant) -> None:
    """Forward supported settings and remove old controls after rebinding."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    device = await entry.runtime_data.async_create()
    backing = BackingLight("light.tunable", ColorMode.COLOR_TEMP)
    replacement = BackingLight("light.basic", ColorMode.ONOFF)
    await hass.data[DATA_COMPONENT].async_add_entities([backing, replacement])
    proxy = await entry.runtime_data.async_create_proxy(
        device.id,
        platform="light",
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    proxy_id = registry.async_get_entity_id("light", DOMAIN, proxy.id)
    assert proxy_id is not None

    async def command(service: str, **data: object) -> None:
        await hass.services.async_call(
            "light", service, {**data, ATTR_ENTITY_ID: proxy_id}, blocking=True
        )
        await hass.async_block_till_done()

    await command(
        SERVICE_TURN_ON, brightness=_BRIGHTNESS, color_temp_kelvin=_TEMPERATURE
    )
    assert backing.last_turn_on == {
        ATTR_BRIGHTNESS: _BRIGHTNESS,
        ATTR_COLOR_TEMP_KELVIN: _TEMPERATURE,
    }
    active = hass.states.get(proxy_id)
    assert active is not None
    assert active.state == STATE_ON
    assert active.attributes[ATTR_BRIGHTNESS] == _BRIGHTNESS
    assert active.attributes[ATTR_COLOR_TEMP_KELVIN] == _TEMPERATURE
    assert active.attributes[ATTR_MIN_COLOR_TEMP_KELVIN] == _MIN_KELVIN
    assert active.attributes[ATTR_MAX_COLOR_TEMP_KELVIN] == _MAX_KELVIN
    await command(SERVICE_TURN_OFF)

    await entry.runtime_data.async_rebind_proxy(
        proxy.id,
        backing_entity_id=replacement.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("light", DOMAIN, proxy.id) == proxy_id
    await command(SERVICE_TURN_ON)
    assert replacement.is_on
    assert not backing.is_on
    rebound = hass.states.get(proxy_id)
    assert rebound is not None
    assert rebound.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.ONOFF]
    assert ATTR_BRIGHTNESS not in rebound.attributes
    assert ATTR_COLOR_TEMP_KELVIN not in rebound.attributes

    hass.states.async_remove(replacement.entity_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
