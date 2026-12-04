"""Running totals that continue a cumulative backing counter across bindings."""

import math
from dataclasses import dataclass
from typing import Any, Self

from homeassistant.components.sensor import (
    ATTR_STATE_CLASS,
    UNIT_CONVERTERS,
    SensorStateClass,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_conversion import BaseUnitConverter

CUMULATIVE_STATE_CLASSES = frozenset(
    {SensorStateClass.TOTAL, SensorStateClass.TOTAL_INCREASING}
)
# Home Assistant's statistics treat a total_increasing drop below 90% of the
# previous reading as a meter reset and smaller drops as negative deltas.
RESET_DROP_RATIO = 0.9


def cumulative_unit(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the unit of a cumulative backing sensor, or None if it is not one."""
    state_class: object = None
    unit: object = None
    if (entry := er.async_get(hass).async_get(entity_id)) is not None:
        state_class = (entry.capabilities or {}).get(ATTR_STATE_CLASS)
        unit = entry.unit_of_measurement
    if (state := hass.states.get(entity_id)) is not None:
        state_class = state.attributes.get(ATTR_STATE_CLASS, state_class)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, unit)
    if state_class not in CUMULATIVE_STATE_CLASSES:
        return None
    return unit if isinstance(unit, str) and unit else None


def unit_converter(from_unit: str, to_unit: str) -> type[BaseUnitConverter] | None:
    """Return a converter that handles both units, if Home Assistant has one."""
    for converter in UNIT_CONVERTERS.values():
        if from_unit in converter.VALID_UNITS and to_unit in converter.VALID_UNITS:
            return converter
    return None


def units_compatible(from_unit: str, to_unit: str) -> bool:
    """Return whether readings in from_unit can be expressed in to_unit."""
    return from_unit == to_unit or unit_converter(from_unit, to_unit) is not None


@dataclass(frozen=True, slots=True)
class Reading:
    """One numeric backing reading expressed in the running total's unit."""

    value: float
    resets_on_drop: bool
    last_reset: str | None


def reading_from_state(state: State | None, unit: str) -> Reading | None:
    """Convert a backing state to a reading, or None when it is not usable."""
    if state is None or (value := _finite_float(state.state)) is None:
        return None
    attributes = state.attributes
    state_class = attributes.get(ATTR_STATE_CLASS)
    backing_unit = attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if state_class not in CUMULATIVE_STATE_CLASSES or not isinstance(backing_unit, str):
        return None
    if (converted := _convert(value, backing_unit, unit)) is None:
        return None
    last_reset = attributes.get("last_reset")
    return Reading(
        value=converted,
        resets_on_drop=state_class == SensorStateClass.TOTAL_INCREASING,
        # Compared as raw text; parsing would only add ambiguity.
        last_reset=str(last_reset) if last_reset is not None else None,
    )


def _finite_float(text: str) -> float | None:
    """Parse a finite number from a state string."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _convert(value: float, from_unit: str, to_unit: str) -> float | None:
    """Express value in to_unit, or return None if the units are incompatible."""
    if from_unit == to_unit:
        return value
    if (converter := unit_converter(from_unit, to_unit)) is None:
        return None
    return converter.convert(value, from_unit, to_unit)


@dataclass(slots=True)
class RunningTotal:
    """Accumulate a backing counter's growth while one binding lasts.

    The total is ``carry`` plus the growth of the current segment, which starts at
    ``baseline``. A new binding generation folds the segment into ``carry`` and
    starts the next one at the first reading, so the total never jumps when a
    proxy is disconnected or moved to a counter with a different reading. A
    backing reset folds the segment and restarts it at zero, as Home Assistant's
    statistics do.
    """

    carry: float = 0.0
    baseline: float | None = None
    last: float | None = None
    generation: int | None = None
    backing_last_reset: str | None = None

    @property
    def value(self) -> float:
        """Return the running total."""
        if self.baseline is None or self.last is None:
            return self.carry
        return self.carry + (self.last - self.baseline)

    def observe(self, reading: Reading, generation: int) -> None:
        """Account for one reading taken under the given binding generation."""
        if self.last is None or generation != self.generation:
            self.carry = self.value
            self.baseline = reading.value
        elif self._is_reset(reading):
            self.carry = self.value
            self.baseline = 0.0
        self.last = reading.value
        self.generation = generation
        self.backing_last_reset = reading.last_reset

    def _is_reset(self, reading: Reading) -> bool:
        """Return whether the backing counter restarted since the last reading."""
        if (
            reading.last_reset is not None
            and self.backing_last_reset is not None
            and reading.last_reset != self.backing_last_reset
        ):
            return True
        return (
            reading.resets_on_drop
            and self.last is not None
            and reading.value < RESET_DROP_RATIO * self.last
        )

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return {
            "carry": self.carry,
            "baseline": self.baseline,
            "last": self.last,
            "generation": self.generation,
            "backing_last_reset": self.backing_last_reset,
        }

    @classmethod
    def from_dict(cls, value: object) -> Self | None:
        """Restore a running total, or None if the stored data is malformed."""
        if not isinstance(value, dict):
            return None
        try:
            carry = _optional_number(value.get("carry"))
            baseline = _optional_number(value.get("baseline"))
            last = _optional_number(value.get("last"))
            generation = _optional_int(value.get("generation"))
            backing_last_reset = _optional_str(value.get("backing_last_reset"))
        except _MalformedError:
            return None
        if carry is None:
            return None
        return cls(
            carry=carry,
            baseline=baseline,
            last=last,
            generation=generation,
            backing_last_reset=backing_last_reset,
        )


class _MalformedError(ValueError):
    """Raised for malformed restored running-total data."""


def _optional_number(value: object) -> float | None:
    """Return a stored finite number as float, None for null."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _MalformedError
    if not math.isfinite(value):
        raise _MalformedError
    return float(value)


def _optional_int(value: object) -> int | None:
    """Return a stored integer, None for null."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise _MalformedError
    return value


def _optional_str(value: object) -> str | None:
    """Return a stored string, None for null."""
    if value is None or isinstance(value, str):
        return value
    raise _MalformedError
