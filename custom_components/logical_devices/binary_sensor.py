"""Binary-sensor proxies for Logical Devices."""

from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .backing_entity import BackingEntityResolver, recorded_backing_attributes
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
    """Set up persisted binary-sensor proxies for a config entry."""
    async_add_entities(
        LogicalDeviceBinarySensor(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "binary_sensor"
    )


class LogicalDeviceBinarySensor(BinarySensorEntity):
    """A binary sensor whose state is supplied by a backing binary sensor."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize a logical-device binary sensor."""
        self._backing_hass = hass
        self._definition = definition
        self._attr_name = resolve_proxy_name(hass, definition)
        self._attr_unique_id = definition.id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, definition.logical_device_id)}
        )
        self._backing_state: State | None = None
        self._resolver = BackingEntityResolver.for_proxy(
            hass,
            definition,
            on_state_update=self._async_backing_state_updated,
        )

    @property
    def available(self) -> bool:
        """Return whether the backing binary sensor is present and available."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
        )

    @property
    def is_on(self) -> bool | None:
        """Return the backing binary sensor's on/off state."""
        if not self.available or self._backing_state is None:
            return None
        if self._backing_state.state == STATE_ON:
            return True
        if self._backing_state.state == STATE_OFF:
            return False
        return None

    @property
    def device_class(self) -> BinarySensorDeviceClass | None:
        """Return a valid device class from the backing binary sensor."""
        if self._backing_state is None:
            value = recorded_backing_attributes(
                self._backing_hass, self._definition
            ).get(ATTR_DEVICE_CLASS)
        else:
            value = self._backing_state.attributes.get(ATTR_DEVICE_CLASS)
        if not isinstance(value, str):
            return None
        try:
            return BinarySensorDeviceClass(value)
        except ValueError:
            return None

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing binary sensor."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Store a new backing state and publish it to Home Assistant."""
        self._backing_state = state
        self.async_write_ha_state()
