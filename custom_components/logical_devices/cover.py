"""Cover proxies for Logical Devices."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.cover import CoverEntity
from homeassistant.components.cover.const import (
    ATTR_CURRENT_POSITION,
    ATTR_IS_CLOSED,
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntityFeature,
    CoverService,
    CoverState,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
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
    CoverEntityFeature.OPEN
    | CoverEntityFeature.CLOSE
    | CoverEntityFeature.STOP
    | CoverEntityFeature.SET_POSITION
)
_MAX_POSITION = 100


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up persisted cover proxies."""
    async_add_entities(
        LogicalDeviceCover(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "cover"
    )


class LogicalDeviceCover(CoverEntity):
    """Mirror a backing cover and forward movement commands."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_available = False
    _attr_supported_features = CoverEntityFeature(0)
    _attr_is_closed = None

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the cover proxy."""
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

    async def async_open_cover(self, **_kwargs: Any) -> None:
        """Open the backing cover."""
        await self._async_forward(CoverService.OPEN, {})

    async def async_close_cover(self, **_kwargs: Any) -> None:
        """Close the backing cover."""
        await self._async_forward(CoverService.CLOSE, {})

    async def async_stop_cover(self, **_kwargs: Any) -> None:
        """Stop the backing cover."""
        await self._async_forward(CoverService.STOP, {})

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Set the backing cover's position."""
        await self._async_forward(
            CoverService.SET_POSITION, {ATTR_POSITION: kwargs[ATTR_POSITION]}
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing cover."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    async def _async_forward(
        self, service: CoverService, data: dict[str, object]
    ) -> None:
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing cover is unavailable")
        await self.hass.services.async_call(
            Platform.COVER,
            service,
            {**data, ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Refresh movement state, position, and supported controls."""
        value = state.state if state is not None else STATE_UNAVAILABLE
        self._attr_available = value != STATE_UNAVAILABLE
        attrs = state.attributes if state is not None else {}
        self._attr_is_opening = value == CoverState.OPENING
        self._attr_is_closing = value == CoverState.CLOSING
        closed = attrs.get(ATTR_IS_CLOSED)
        if value in (CoverState.CLOSED, CoverState.OPEN):
            self._attr_is_closed = value == CoverState.CLOSED
        else:
            self._attr_is_closed = (
                closed if self.available and isinstance(closed, bool) else None
            )
        position = attrs.get(ATTR_CURRENT_POSITION)
        self._attr_current_cover_position = (
            position
            if self.available
            and type(position) is int
            and 0 <= position <= _MAX_POSITION
            else None
        )
        features = attrs.get(ATTR_SUPPORTED_FEATURES)
        self._attr_supported_features = (
            CoverEntityFeature(features & _SUPPORTED_FEATURES)
            if isinstance(features, int)
            and not isinstance(features, bool)
            and features >= 0
            else CoverEntityFeature(0)
        )
        device_class = attrs.get(ATTR_DEVICE_CLASS)
        self._attr_device_class = (
            CoverDeviceClass(device_class)
            if isinstance(device_class, str) and device_class in CoverDeviceClass
            else None
        )
        self.async_write_ha_state()
