"""Button proxies for Logical Devices."""

from typing import TYPE_CHECKING

from homeassistant.components.button import SERVICE_PRESS, ButtonEntity
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, Platform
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
    """Set up persisted button proxies."""
    async_add_entities(
        LogicalDeviceButton(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "button"
    )


class LogicalDeviceButton(ButtonEntity):
    """Forward presses to a backing button."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_available = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the button proxy."""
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

    async def async_press(self) -> None:
        """Press the currently resolved backing button."""
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing button is unavailable")
        await self.hass.services.async_call(
            Platform.BUTTON,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing button."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Update availability while Home Assistant owns the press timestamp."""
        available = state is not None and state.state != STATE_UNAVAILABLE
        if available != self.available:
            self._attr_available = available
            self.async_write_ha_state()
