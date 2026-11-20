"""Sensor proxies for Logical Devices."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    ATTR_OPTIONS,
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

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
    """Set up persisted sensor proxies for a config entry."""
    async_add_entities(
        LogicalDeviceSensor(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "sensor"
    )


class LogicalDeviceSensor(SensorEntity):
    """A sensor whose state is supplied by a backing sensor."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize a logical-device sensor."""
        self._backing_hass = hass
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
        """Return whether the backing sensor is present and available."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
        )

    @property
    def native_value(self) -> StateType:
        """Return the backing sensor's state."""
        if not self.available or self._backing_state is None:
            return None
        return self._backing_state.state

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Return a valid sensor device class from the backing sensor."""
        value = self._backing_attribute(ATTR_DEVICE_CLASS)
        if not isinstance(value, str):
            return None
        try:
            return SensorDeviceClass(value)
        except ValueError:
            return None

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the backing sensor's unit of measurement."""
        value = self._backing_attribute(ATTR_UNIT_OF_MEASUREMENT)
        return value if isinstance(value, str) else None

    @property
    def options(self) -> list[str] | None:
        """Mirror valid options from an enum backing sensor."""
        if self.device_class is not SensorDeviceClass.ENUM:
            return None
        value = self._backing_attribute(ATTR_OPTIONS)
        if not isinstance(value, list) or not all(
            isinstance(option, str) for option in value
        ):
            return None
        return value.copy()

    @property
    def state_class(self) -> SensorStateClass | None:
        """Return a valid state class from the backing sensor."""
        value = self._backing_attribute(ATTR_STATE_CLASS)
        if not isinstance(value, str):
            return None
        try:
            return SensorStateClass(value)
        except ValueError:
            return None

    @property
    def suggested_display_precision(self) -> int | None:
        """Mirror the effective display precision of the backing sensor."""
        entity_id = self._resolver.current_entity_id
        if entity_id is None:
            return None
        registry_entry = er.async_get(self._backing_hass).async_get(entity_id)
        if registry_entry is None:
            return None
        sensor_options = registry_entry.options.get("sensor")
        if sensor_options is None:
            return None
        for option in ("display_precision", "suggested_display_precision"):
            precision = sensor_options.get(option)
            if isinstance(precision, int) and not isinstance(precision, bool):
                return precision
        return None

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing sensor."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Store a new backing state and publish it to Home Assistant."""
        self._backing_state = state
        self.async_write_ha_state()

    def _backing_attribute(self, name: str) -> Any:
        """Return an attribute from the current backing state."""
        if self._backing_state is None:
            return None
        return self._backing_state.attributes.get(name)
