"""Number proxies for Logical Devices."""

from math import isfinite
from typing import TYPE_CHECKING, Any

from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_MIN,
    ATTR_STEP,
    ATTR_VALUE,
    DEFAULT_MAX_VALUE,
    DEFAULT_MIN_VALUE,
    SERVICE_SET_VALUE,
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_MODE,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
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
    """Set up persisted number proxies for a config entry."""
    async_add_entities(
        LogicalDeviceNumber(hass, proxy)
        for proxy in entry.runtime_data.proxies
        if proxy.platform == "number"
    )


class LogicalDeviceNumber(NumberEntity):
    """A number backed by another Home Assistant number."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize a logical-device number."""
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
        """Return whether the backing number has a valid available value."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
            and self._native_value() is not None
        )

    @property
    def native_value(self) -> float | None:
        """Return the backing number's native value."""
        if not self.available:
            return None
        return self._native_value()

    @property
    def native_min_value(self) -> float:
        """Return the backing number's minimum value."""
        value = self._numeric_attribute(ATTR_MIN)
        return value if value is not None else DEFAULT_MIN_VALUE

    @property
    def native_max_value(self) -> float:
        """Return the backing number's maximum value."""
        value = self._numeric_attribute(ATTR_MAX)
        return value if value is not None else DEFAULT_MAX_VALUE

    @property
    def native_step(self) -> float | None:
        """Return the backing number's step size."""
        return self._numeric_attribute(ATTR_STEP)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the backing number's native unit."""
        value = self._backing_attribute(ATTR_UNIT_OF_MEASUREMENT)
        return value if isinstance(value, str) else None

    @property
    def device_class(self) -> NumberDeviceClass | None:
        """Return a valid backing number device class."""
        value = self._backing_attribute(ATTR_DEVICE_CLASS)
        if not isinstance(value, str):
            return None
        try:
            return NumberDeviceClass(value)
        except ValueError:
            return None

    @property
    def mode(self) -> NumberMode:
        """Return the backing number's display mode."""
        value = self._backing_attribute(ATTR_MODE)
        if not isinstance(value, str):
            return NumberMode.AUTO
        try:
            return NumberMode(value)
        except ValueError:
            return NumberMode.AUTO

    async def async_set_native_value(self, value: float) -> None:
        """Set the currently resolved backing number's value."""
        entity_id = self._resolver.current_entity_id
        if entity_id is None or self._resolver.current_state is None:
            raise HomeAssistantError("Backing number is missing")
        await self.hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value},
            blocking=True,
            context=self._context,
        )

    async def async_added_to_hass(self) -> None:
        """Start monitoring the backing number."""
        await super().async_added_to_hass()
        self.async_on_remove(self._resolver.async_stop)
        self._resolver.async_start()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Store a new backing state and publish it to Home Assistant."""
        self._backing_state = state
        self.async_write_ha_state()

    def _native_value(self) -> float | None:
        """Parse the backing state as a finite float."""
        if self._backing_state is None:
            return None
        return _finite_float(self._backing_state.state)

    def _numeric_attribute(self, name: str) -> float | None:
        """Return a finite numeric backing-state attribute."""
        return _finite_float(self._backing_attribute(name))

    def _backing_attribute(self, name: str) -> Any:
        """Return a backing-state attribute, or its registry record without a state."""
        if self._backing_state is None:
            return recorded_backing_attributes(
                self._backing_hass, self._definition
            ).get(name)
        return self._backing_state.attributes.get(name)


def _finite_float(value: object) -> float | None:
    """Convert a numeric value to a finite float without accepting booleans."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        result = float(value)
    except TypeError, ValueError:
        return None
    return result if isfinite(result) else None
