"""Fan proxies for Logical Devices."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.fan import (
    ATTR_PERCENTAGE,
    ATTR_PERCENTAGE_STEP,
    ATTR_PRESET_MODE,
    ATTR_PRESET_MODES,
    FanEntity,
    FanEntityFeature,
    FanService,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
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

_SUPPORTED_FEATURES = (
    FanEntityFeature.TURN_ON
    | FanEntityFeature.TURN_OFF
    | FanEntityFeature.SET_SPEED
    | FanEntityFeature.PRESET_MODE
)
_FULL_SPEED = 100


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up persisted fan proxies."""
    async_add_entities(
        LogicalDeviceFan(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "fan"
    )


class LogicalDeviceFan(FanEntity):
    """Mirror and control a backing fan."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_available = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the fan proxy."""
        self._attr_name = resolve_proxy_name(hass, definition)
        self._attr_unique_id = definition.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, definition.logical_device_id)}
        )
        self._resolver = BackingEntityResolver(
            hass,
            entity_registry_id=definition.backing_entity_registry_id,
            fallback_entity_id=definition.backing_entity_id,
            on_state_update=self._async_backing_state_updated,
        )

    @property
    def is_on(self) -> bool | None:
        """Return the backing on/off state independently of speed or preset."""
        state = self._resolver.current_state
        if state is None or state.state not in (STATE_ON, STATE_OFF):
            return None
        return state.state == STATE_ON

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **_kwargs: Any,
    ) -> None:
        """Turn on the backing fan with the requested options."""
        data: dict[str, object] = {}
        if percentage is not None:
            data[ATTR_PERCENTAGE] = percentage
        if preset_mode is not None:
            data[ATTR_PRESET_MODE] = preset_mode
        await self._async_forward(FanService.TURN_ON, data)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn off the backing fan."""
        await self._async_forward(FanService.TURN_OFF, {})

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the backing fan's speed."""
        await self._async_forward(
            FanService.SET_PERCENTAGE, {ATTR_PERCENTAGE: percentage}
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the backing fan's preset."""
        await self._async_forward(
            FanService.SET_PRESET_MODE, {ATTR_PRESET_MODE: preset_mode}
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing fan."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    async def _async_forward(
        self, service: FanService, data: dict[str, object]
    ) -> None:
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing fan is unavailable")
        await self.hass.services.async_call(
            Platform.FAN,
            service,
            {**data, ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Refresh the fan state and capabilities from the backing entity."""
        self._attr_available = state is not None and state.state != STATE_UNAVAILABLE
        attributes = state.attributes if state is not None else {}
        features = attributes.get(ATTR_SUPPORTED_FEATURES)
        self._attr_supported_features = (
            FanEntityFeature(features & _SUPPORTED_FEATURES)
            if isinstance(features, int)
            and not isinstance(features, bool)
            and features >= 0
            else FanEntityFeature(0)
        )
        percentage = attributes.get(ATTR_PERCENTAGE) if self.available else None
        self._attr_percentage = (
            percentage
            if type(percentage) is int and 0 <= percentage <= _FULL_SPEED
            else None
        )
        step = attributes.get(ATTR_PERCENTAGE_STEP)
        self._attr_speed_count = (
            round(_FULL_SPEED / step)
            if isinstance(step, (int, float))
            and not isinstance(step, bool)
            and 1 <= step <= _FULL_SPEED
            else _FULL_SPEED
        )
        preset = attributes.get(ATTR_PRESET_MODE) if self.available else None
        self._attr_preset_mode = preset if isinstance(preset, str) else None
        presets = attributes.get(ATTR_PRESET_MODES)
        self._attr_preset_modes = (
            [mode for mode in presets if isinstance(mode, str)]
            if isinstance(presets, (list, tuple))
            else None
        )
        self.async_write_ha_state()
