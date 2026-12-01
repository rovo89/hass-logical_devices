"""Select proxies for Logical Devices."""

from typing import TYPE_CHECKING

from homeassistant.components.select import ATTR_OPTIONS, SelectEntity
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_OPTION,
    SERVICE_SELECT_OPTION,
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
    """Set up persisted select proxies."""
    async_add_entities(
        LogicalDeviceSelect(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "select"
    )


class LogicalDeviceSelect(SelectEntity):
    """Mirror the choices and current option of a backing select."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize the select proxy."""
        self._attr_name = resolve_proxy_name(hass, definition)
        self._attr_unique_id = definition.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, definition.logical_device_id)}
        )
        self._attr_options = []
        self._attr_available = False
        self._resolver = BackingEntityResolver(
            hass,
            entity_registry_id=definition.backing_entity_registry_id,
            fallback_entity_id=definition.backing_entity_id,
            on_state_update=self._async_backing_state_updated,
        )

    async def async_select_option(self, option: str) -> None:
        """Select an option on the currently resolved backing entity."""
        entity_id = self._resolver.current_entity_id
        if entity_id is None or not self.available:
            raise HomeAssistantError("Backing select is unavailable")
        await self.hass.services.async_call(
            Platform.SELECT,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: entity_id, ATTR_OPTION: option},
            blocking=True,
            context=self._context,
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing select."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Refresh choices, current option, and availability together."""
        self._attr_available = state is not None and state.state != STATE_UNAVAILABLE
        options = state.attributes.get(ATTR_OPTIONS) if state is not None else None
        self._attr_options = (
            [option for option in options if isinstance(option, str)]
            if isinstance(options, (list, tuple))
            else []
        )
        self._attr_current_option = (
            state.state
            if state is not None and self.available and state.state in self.options
            else None
        )
        self.async_write_ha_state()
