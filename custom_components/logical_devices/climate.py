"""Climate proxies for Logical Devices."""

from math import isfinite
from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate.const import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ATTR_TARGET_TEMP_STEP,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    ATTR_TEMPERATURE,
    PRECISION_TENTHS,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .backing_entity import BackingEntityResolver
from .const import DOMAIN
from .proxy_name import resolve_proxy_name

if TYPE_CHECKING:
    from . import LogicalDevicesConfigEntry
    from .models import ProxyDefinition

_TEMPERATURE_FEATURES = (
    ClimateEntityFeature.TARGET_TEMPERATURE
    | ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up persisted climate proxies."""
    async_add_entities(
        LogicalDeviceClimate(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "climate"
    )


class LogicalDeviceClimate(ClimateEntity):
    """Mirror a backing climate entity's HVAC mode and temperature controls."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_precision = PRECISION_TENTHS

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the climate proxy."""
        self._attr_name = resolve_proxy_name(hass, definition)
        self._attr_unique_id = definition.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, definition.logical_device_id)}
        )
        self._backing_state: State | None = None
        self._resolver = BackingEntityResolver(
            hass,
            entity_registry_id=definition.backing_entity_registry_id,
            fallback_entity_id=definition.backing_entity_id,
            on_state_update=self._async_backing_state_updated,
        )

    @property
    def available(self) -> bool:
        """Return whether the backing climate entity is available."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
        )

    @property
    def native_temperature_unit(self) -> str:
        """Use the system unit published by Home Assistant climate entities."""
        return self.hass.config.units.temperature_unit

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Return the current HVAC mode."""
        if self._backing_state is None:
            return None
        value = self._backing_state.state
        return HVACMode(value) if value in HVACMode else None

    @property
    def hvac_modes(self) -> list[HVACMode]:
        """Return the backing entity's recognized HVAC modes."""
        modes = self._attribute(ATTR_HVAC_MODES)
        if not isinstance(modes, (list, tuple)):
            return []
        return [
            HVACMode(mode)
            for mode in modes
            if isinstance(mode, str) and mode in HVACMode
        ]

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return the current HVAC action."""
        value = self._attribute(ATTR_HVAC_ACTION)
        return (
            HVACAction(value)
            if isinstance(value, str) and value in HVACAction
            else None
        )

    @property
    def supported_features(self) -> ClimateEntityFeature:
        """Expose the backing temperature controls implemented by this proxy."""
        value = self._attribute(ATTR_SUPPORTED_FEATURES)
        if not isinstance(value, int) or isinstance(value, bool):
            return ClimateEntityFeature(0)
        return ClimateEntityFeature(value & _TEMPERATURE_FEATURES)

    @property
    def native_current_temperature(self) -> float | None:
        """Return the backing current temperature."""
        return self._temperature(ATTR_CURRENT_TEMPERATURE)

    @property
    def native_target_temperature(self) -> float | None:
        """Return the backing target temperature."""
        return self._temperature(ATTR_TEMPERATURE)

    @property
    def native_target_temperature_low(self) -> float | None:
        """Return the backing target temperature low."""
        return self._temperature(ATTR_TARGET_TEMP_LOW)

    @property
    def native_target_temperature_high(self) -> float | None:
        """Return the backing target temperature high."""
        return self._temperature(ATTR_TARGET_TEMP_HIGH)

    @property
    def target_temperature_step(self) -> float | None:
        """Return the backing target temperature step."""
        return self._temperature(ATTR_TARGET_TEMP_STEP)

    @property
    def min_temp(self) -> float:
        """Return the backing min temp."""
        value = self._temperature(ATTR_MIN_TEMP)
        return super().min_temp if value is None else value

    @property
    def max_temp(self) -> float:
        """Return the backing max temp."""
        value = self._temperature(ATTR_MAX_TEMP)
        return super().max_temp if value is None else value

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the backing entity's HVAC mode."""
        await self._async_forward(SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: hvac_mode})

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Forward setpoints in the system temperature unit."""
        await self._async_forward(
            SERVICE_SET_TEMPERATURE,
            {
                key: kwargs[key]
                for key in (
                    ATTR_TEMPERATURE,
                    ATTR_TARGET_TEMP_LOW,
                    ATTR_TARGET_TEMP_HIGH,
                    ATTR_HVAC_MODE,
                )
                if key in kwargs
            },
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing climate entity."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    async def _async_forward(self, service: str, data: dict[str, object]) -> None:
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing climate entity is unavailable")
        await self.hass.services.async_call(
            Platform.CLIMATE,
            service,
            {**data, ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    def _attribute(self, key: str) -> object:
        if self._backing_state is None or not self.available:
            return None
        return self._backing_state.attributes.get(key)

    def _temperature(self, key: str) -> float | None:
        value = self._attribute(key)
        if (
            isinstance(value, (float, int))
            and not isinstance(value, bool)
            and isfinite(value)
        ):
            return float(value)
        return None

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Publish changes from the backing entity."""
        self._backing_state = state
        self.async_write_ha_state()
