"""Light proxies for Logical Devices."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_SUPPORTED_COLOR_MODES,
    DEFAULT_MAX_KELVIN,
    DEFAULT_MIN_KELVIN,
    ColorMode,
    LightEntity,
    brightness_supported,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up persisted light proxies."""
    async_add_entities(
        LogicalDeviceLight(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "light"
    )


class LogicalDeviceLight(LightEntity):
    """Expose the backing light's supported power and white-light controls."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_available = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the light proxy."""
        self._attr_name = resolve_proxy_name(hass, definition)
        self._attr_unique_id = definition.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, definition.logical_device_id)}
        )
        self._attr_supported_color_modes = {ColorMode.ONOFF}
        self._resolver = BackingEntityResolver(
            hass,
            entity_registry_id=definition.backing_entity_registry_id,
            fallback_entity_id=definition.backing_entity_id,
            on_state_update=self._async_backing_state_updated,
        )

    @property
    def is_on(self) -> bool | None:
        """Return the backing light's on/off state."""
        state = self._resolver.current_state
        if state is None or state.state not in (STATE_ON, STATE_OFF):
            return None
        return state.state == STATE_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the backing light with supported settings."""
        modes = self.supported_color_modes or {ColorMode.ONOFF}
        data: dict[str, object] = {}
        if ATTR_BRIGHTNESS in kwargs and brightness_supported(modes):
            data[ATTR_BRIGHTNESS] = kwargs[ATTR_BRIGHTNESS]
        if ATTR_COLOR_TEMP_KELVIN in kwargs and ColorMode.COLOR_TEMP in modes:
            data[ATTR_COLOR_TEMP_KELVIN] = kwargs[ATTR_COLOR_TEMP_KELVIN]
        await self._async_forward(SERVICE_TURN_ON, data)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn off the backing light."""
        await self._async_forward(SERVICE_TURN_OFF, {})

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing light."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    async def _async_forward(self, service: str, data: dict[str, object]) -> None:
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing light is unavailable")
        await self.hass.services.async_call(
            Platform.LIGHT,
            service,
            {**data, ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Refresh state and supported controls from the backing light."""
        self._attr_available = state is not None and state.state != STATE_UNAVAILABLE
        attrs = state.attributes if state is not None else {}
        mode = _proxy_color_mode(attrs.get(ATTR_SUPPORTED_COLOR_MODES))
        self._attr_supported_color_modes = {mode}
        # Report the projected mode while preserving brightness in any backing
        # color mode. Home Assistant publishes a null temperature outside CT mode.
        self._attr_color_mode = mode
        brightness = attrs.get(ATTR_BRIGHTNESS)
        temperature = attrs.get(ATTR_COLOR_TEMP_KELVIN)
        self._attr_brightness = brightness if type(brightness) is int else None
        self._attr_color_temp_kelvin = temperature if type(temperature) is int else None
        minimum = _positive_int(
            attrs.get(ATTR_MIN_COLOR_TEMP_KELVIN), DEFAULT_MIN_KELVIN
        )
        maximum = _positive_int(
            attrs.get(ATTR_MAX_COLOR_TEMP_KELVIN), DEFAULT_MAX_KELVIN
        )
        if minimum > maximum:
            minimum, maximum = DEFAULT_MIN_KELVIN, DEFAULT_MAX_KELVIN
        self._attr_min_color_temp_kelvin = minimum
        self._attr_max_color_temp_kelvin = maximum
        self.async_write_ha_state()


def _proxy_color_mode(raw_modes: object) -> ColorMode:
    if not isinstance(raw_modes, (list, tuple, set, frozenset)):
        return ColorMode.ONOFF
    modes = {
        ColorMode(mode)
        for mode in raw_modes
        if isinstance(mode, str) and mode in ColorMode
    }
    if ColorMode.COLOR_TEMP in modes:
        return ColorMode.COLOR_TEMP
    return ColorMode.BRIGHTNESS if brightness_supported(modes) else ColorMode.ONOFF


def _positive_int(value: object, default: int) -> int:
    return value if type(value) is int and value > 0 else default
