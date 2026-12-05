"""Sensor proxies for Logical Devices."""

from dataclasses import dataclass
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
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .backing_entity import BackingEntityResolver, recorded_backing_attributes
from .const import DOMAIN
from .proxy_name import resolve_proxy_name
from .running_total import RunningTotal, reading_from_state

if TYPE_CHECKING:
    from datetime import datetime

    from . import LogicalDevicesConfigEntry
    from .models import ProxyDefinition


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up persisted sensor proxies for a config entry."""
    async_add_entities(
        (
            LogicalDeviceRunningTotalSensor(hass, proxy)
            if proxy.running_total
            else LogicalDeviceSensor(hass, proxy)
        )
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
        """Return whether the backing sensor is present and available."""
        return (
            self._backing_state is not None
            and self._backing_state.state != STATE_UNAVAILABLE
        )

    @property
    def native_value(self) -> StateType:
        """Return the backing sensor's state; an unknown state stays unknown."""
        if (
            not self.available
            or self._backing_state is None
            or self._backing_state.state == STATE_UNKNOWN
        ):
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
        """Return a backing-state attribute, or its registry record without a state."""
        if self._backing_state is None:
            return recorded_backing_attributes(
                self._backing_hass, self._definition
            ).get(name)
        return self._backing_state.attributes.get(name)


@dataclass(frozen=True, slots=True)
class RunningTotalExtraData(ExtraStoredData):
    """Restorable state of a running-total sensor proxy."""

    total: dict[str, Any]
    started: str

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return {"total": self.total, "started": self.started}


class LogicalDeviceRunningTotalSensor(LogicalDeviceSensor, RestoreEntity):
    """A sensor proxy keeping a running total of its cumulative backing counter.

    The total grows only with the backing counter's growth while bound, survives
    restarts, and continues without a jump after the proxy is disconnected or
    rebound to another counter. It is published as a ``total`` sensor whose
    ``last_reset`` is the start of the running total.
    """

    def __init__(self, hass: HomeAssistant, definition: ProxyDefinition) -> None:
        """Initialize a running-total sensor proxy."""
        super().__init__(hass, definition)
        if definition.running_total_unit is None:  # The model guarantees a unit.
            raise ValueError(definition.id)
        self._unit = definition.running_total_unit
        self._binding_generation = definition.binding_generation
        self._total = RunningTotal()
        self._started = dt_util.utcnow()
        self._has_reading = False

    @property
    def available(self) -> bool:
        """Return whether the bound backing counter supplies a usable reading."""
        return self._has_reading

    @property
    def native_value(self) -> StateType:
        """Return the running total."""
        return self._total.value if self._has_reading else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit fixed when the running total was created."""
        return self._unit

    @property
    def state_class(self) -> SensorStateClass | None:
        """Return the total state class of a running total."""
        return SensorStateClass.TOTAL

    @property
    def last_reset(self) -> datetime | None:
        """Return when the running total started."""
        return self._started

    @property
    def extra_restore_state_data(self) -> RunningTotalExtraData:
        """Return the state needed to continue the total after a restart."""
        return RunningTotalExtraData(
            total=self._total.as_dict(),
            started=self._started.isoformat(),
        )

    async def async_added_to_hass(self) -> None:
        """Restore the total before the first backing reading arrives."""
        if (extra := await self.async_get_last_extra_data()) is not None:
            data = extra.as_dict()
            if (total := RunningTotal.from_dict(data.get("total"))) is not None:
                self._total = total
            started = data.get("started")
            if isinstance(started, str) and (parsed := dt_util.parse_datetime(started)):
                self._started = parsed
        await super().async_added_to_hass()

    @callback
    def _async_backing_state_updated(self, state: State | None) -> None:
        """Account for a backing reading and publish the running total."""
        reading = reading_from_state(state, self._unit)
        self._has_reading = reading is not None
        if reading is not None:
            self._total.observe(reading, self._binding_generation)
        super()._async_backing_state_updated(state)
