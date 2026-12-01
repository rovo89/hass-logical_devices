"""Runtime coverage for climate proxies."""

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.components.climate.const import DATA_COMPONENT
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    STATE_UNAVAILABLE,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN

CURRENT_F = 68
INITIAL_TARGET_F = 70
UPDATED_TARGET_C = 25
RANGE_LOW_F = 65
RANGE_HIGH_F = 75


class CelsiusThermostat(ClimateEntity):
    """A backing thermostat with a Celsius-native setpoint."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_current_temperature = 20.0
    _attr_native_target_temperature = 21.0
    _attr_hvac_mode = HVACMode.HEAT
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE

    @property
    def hvac_modes(self) -> list[HVACMode]:
        """Return available HVAC modes."""
        return [HVACMode.HEAT, HVACMode.OFF]

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Apply a setpoint in Celsius."""
        self._attr_native_target_temperature = kwargs[ATTR_TEMPERATURE]
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Apply an HVAC mode."""
        self._attr_hvac_mode = hvac_mode
        self.async_write_ha_state()


async def test_climate_proxy_commands_and_rebind(hass: HomeAssistant) -> None:
    """HA converts setpoints once and rebind refreshes capabilities in place."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    manager = entry.runtime_data
    device = await manager.async_create()
    backing = CelsiusThermostat()
    backing.entity_id = "climate.celsius_backing"
    await hass.data[DATA_COMPONENT].async_add_entities([backing])
    await hass.async_block_till_done()

    proxy = await manager.async_create_proxy(
        device.id,
        platform="climate",
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    proxy_id = registry.async_get_entity_id("climate", DOMAIN, proxy.id)
    assert proxy_id is not None
    initial = hass.states.get(proxy_id)
    assert initial is not None
    assert initial.state == "heat"
    assert initial.attributes["current_temperature"] == CURRENT_F
    assert initial.attributes[ATTR_TEMPERATURE] == INITIAL_TARGET_F

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {ATTR_ENTITY_ID: proxy_id, ATTR_TEMPERATURE: 77},
        blocking=True,
    )
    assert backing.native_target_temperature == UPDATED_TARGET_C
    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {ATTR_ENTITY_ID: proxy_id, "hvac_mode": "off"},
        blocking=True,
    )
    assert backing.hvac_mode == HVACMode.OFF

    replacement_id = "climate.range_backing"
    hass.states.async_set(
        replacement_id,
        "heat_cool",
        {
            "hvac_modes": ["heat_cool", "off"],
            "supported_features": ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
            | ClimateEntityFeature.PRESET_MODE,
            "target_temp_low": RANGE_LOW_F,
            "target_temp_high": RANGE_HIGH_F,
        },
    )
    await entry.runtime_data.async_rebind_proxy(
        proxy.id, backing_entity_id=replacement_id, backing_entity_registry_id=None
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("climate", DOMAIN, proxy.id) == proxy_id
    rebound = hass.states.get(proxy_id)
    assert rebound is not None
    assert rebound.state == "heat_cool"
    assert (
        rebound.attributes["supported_features"]
        == ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
    )
    assert rebound.attributes["target_temp_low"] == RANGE_LOW_F
    assert rebound.attributes["target_temp_high"] == RANGE_HIGH_F

    hass.states.async_remove(replacement_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
