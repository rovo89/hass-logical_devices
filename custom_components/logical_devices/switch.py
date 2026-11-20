"""Switch proxies for Logical Devices."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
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
    """Set up persisted switch proxies for a config entry."""
    async_add_entities(
        LogicalDeviceSwitch(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "switch"
    )


class LogicalDeviceSwitch(SwitchEntity):
    """A switch backed by another Home Assistant switch."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize a logical-device switch."""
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
        """Return whether the backing switch is present and available."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
        )

    @property
    def is_on(self) -> bool | None:
        """Return the backing switch's on/off state."""
        if not self.available or self._backing_state is None:
            return None
        if self._backing_state.state == STATE_ON:
            return True
        if self._backing_state.state == STATE_OFF:
            return False
        return None

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Turn on the currently resolved backing switch."""
        await self._async_call_backing_service(SERVICE_TURN_ON)

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Turn off the currently resolved backing switch."""
        await self._async_call_backing_service(SERVICE_TURN_OFF)

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing switch."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    async def _async_call_backing_service(self, service: str) -> None:
        """Forward a command to the currently resolved backing switch."""
        entity_id = self._resolver.current_entity_id
        if entity_id is None or self._resolver.current_state is None:
            raise HomeAssistantError("Backing switch is missing")
        await self.hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {ATTR_ENTITY_ID: entity_id},
            blocking=True,
            context=self._context,
        )

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Store a new backing state and publish it to Home Assistant."""
        self._backing_state = state
        self.async_write_ha_state()
