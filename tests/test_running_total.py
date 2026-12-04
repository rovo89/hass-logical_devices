"""Tests for running-total accounting of cumulative backing counters."""

import pytest
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_conversion import EnergyConverter

from custom_components.logical_devices.running_total import (
    Reading,
    RunningTotal,
    cumulative_unit,
    reading_from_state,
    unit_converter,
    units_compatible,
)

KWH = UnitOfEnergy.KILO_WATT_HOUR


def _reading(
    value: float,
    *,
    resets_on_drop: bool = False,
    last_reset: str | None = None,
) -> Reading:
    """Create a reading in the running total's unit."""
    return Reading(value=value, resets_on_drop=resets_on_drop, last_reset=last_reset)


def test_rebinding_to_another_counter_never_jumps() -> None:
    """Growth is counted per binding; a new counter's reading is only a start."""
    total = RunningTotal()

    total.observe(_reading(100), generation=0)
    assert total.value == 0
    total.observe(_reading(103), generation=0)
    assert total.value == pytest.approx(3)
    total.observe(_reading(200), generation=1)
    assert total.value == pytest.approx(3)
    total.observe(_reading(201.5), generation=1)
    assert total.value == pytest.approx(4.5)


def test_growth_while_disconnected_is_excluded() -> None:
    """Reconnecting to the same counter starts a new segment at its reading."""
    total = RunningTotal()
    total.observe(_reading(100), generation=0)
    total.observe(_reading(103), generation=0)

    # Generation 1 was the unbound interval; the counter kept counting meanwhile.
    total.observe(_reading(150), generation=2)
    assert total.value == pytest.approx(3)
    total.observe(_reading(151), generation=2)
    assert total.value == pytest.approx(4)


def test_growth_during_downtime_is_counted() -> None:
    """A restored total adds growth that happened while it was not running."""
    total = RunningTotal()
    total.observe(_reading(100), generation=0)
    total.observe(_reading(103), generation=0)
    restored = RunningTotal.from_dict(total.as_dict())
    assert restored is not None

    restored.observe(_reading(110), generation=0)

    assert restored.value == pytest.approx(10)


def test_total_increasing_reset_counts_the_new_reading() -> None:
    """A large drop restarts the counter at zero, as Home Assistant assumes."""
    total = RunningTotal()
    total.observe(_reading(100, resets_on_drop=True), generation=0)
    total.observe(_reading(103, resets_on_drop=True), generation=0)

    total.observe(_reading(0.5, resets_on_drop=True), generation=0)
    assert total.value == pytest.approx(3.5)
    total.observe(_reading(1.5, resets_on_drop=True), generation=0)
    assert total.value == pytest.approx(4.5)


def test_small_dip_is_a_negative_delta() -> None:
    """A drop of less than ten percent is not a reset."""
    total = RunningTotal()
    total.observe(_reading(100, resets_on_drop=True), generation=0)
    total.observe(_reading(103, resets_on_drop=True), generation=0)

    total.observe(_reading(101, resets_on_drop=True), generation=0)
    assert total.value == pytest.approx(1)
    total.observe(_reading(104, resets_on_drop=True), generation=0)
    assert total.value == pytest.approx(4)


def test_changed_last_reset_is_a_reset() -> None:
    """A total counter with a new last_reset restarted at zero."""
    total = RunningTotal()
    total.observe(_reading(100, last_reset="2024-01-01T00:00:00"), generation=0)
    total.observe(_reading(103, last_reset="2024-01-01T00:00:00"), generation=0)

    total.observe(_reading(0.2, last_reset="2026-12-05T08:00:00"), generation=0)

    assert total.value == pytest.approx(3.2)


def test_total_without_reset_marker_accepts_decreases() -> None:
    """A total counter without last_reset may legitimately decrease."""
    total = RunningTotal()
    total.observe(_reading(100), generation=0)
    total.observe(_reading(50), generation=0)

    assert total.value == pytest.approx(-50)


def test_first_last_reset_is_not_a_reset() -> None:
    """A last_reset that appears for the first time only becomes the reference."""
    total = RunningTotal()
    total.observe(_reading(100), generation=0)

    total.observe(_reading(101, last_reset="2024-01-01T00:00:00"), generation=0)

    assert total.value == pytest.approx(1)


def test_restored_data_round_trips() -> None:
    """The persisted form restores the same accounting state."""
    total = RunningTotal(
        carry=3.0,
        baseline=200.0,
        last=201.5,
        generation=1,
        backing_last_reset="2024-01-01T00:00:00",
    )

    assert RunningTotal.from_dict(total.as_dict()) == total
    assert RunningTotal.from_dict({"carry": 1}) == RunningTotal(carry=1.0)


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        {},
        {"carry": None},
        {"carry": "1"},
        {"carry": True},
        {"carry": float("nan")},
        {"carry": 1, "baseline": "2"},
        {"carry": 1, "last": float("inf")},
        {"carry": 1, "generation": 1.5},
        {"carry": 1, "generation": False},
        {"carry": 1, "backing_last_reset": 5},
    ],
)
def test_malformed_restored_data_is_ignored(value: object) -> None:
    """Malformed restore data is discarded instead of corrupting the total."""
    assert RunningTotal.from_dict(value) is None


def _state(
    value: str,
    *,
    state_class: str | None = SensorStateClass.TOTAL,
    unit: str | None = KWH,
    last_reset: str | None = None,
) -> State:
    """Create a backing sensor state."""
    attributes: dict[str, str] = {}
    if state_class is not None:
        attributes["state_class"] = state_class
    if unit is not None:
        attributes["unit_of_measurement"] = unit
    if last_reset is not None:
        attributes["last_reset"] = last_reset
    return State("sensor.meter", value, attributes)


def test_reading_converts_units_and_keeps_reset_markers() -> None:
    """Readings are expressed in the running total's unit."""
    reading = reading_from_state(
        _state("1500", unit=UnitOfEnergy.WATT_HOUR, last_reset="2024-01-01"),
        KWH,
    )

    assert reading == Reading(value=1.5, resets_on_drop=False, last_reset="2024-01-01")
    increasing = reading_from_state(
        _state("2", state_class=SensorStateClass.TOTAL_INCREASING), KWH
    )
    assert increasing == Reading(value=2.0, resets_on_drop=True, last_reset=None)


@pytest.mark.parametrize(
    "state",
    [
        None,
        _state("unavailable"),
        _state("unknown"),
        _state("nan"),
        _state("12", state_class=SensorStateClass.MEASUREMENT),
        _state("12", state_class=None),
        _state("12", unit=None),
        _state("12", unit=UnitOfVolume.CUBIC_METERS),
    ],
)
def test_unusable_states_give_no_reading(state: State | None) -> None:
    """Missing, non-numeric, non-cumulative, or incompatible states are ignored."""
    assert reading_from_state(state, KWH) is None


def test_unit_compatibility_uses_home_assistant_converters() -> None:
    """Units convert only within one Home Assistant converter."""
    assert unit_converter(UnitOfEnergy.WATT_HOUR, KWH) is EnergyConverter
    assert unit_converter(UnitOfVolume.CUBIC_METERS, KWH) is None
    assert units_compatible(KWH, KWH)
    assert units_compatible(UnitOfEnergy.WATT_HOUR, KWH)
    assert not units_compatible(UnitOfVolume.CUBIC_METERS, KWH)
    assert not units_compatible("bananas", "bananas" + "s")


async def test_cumulative_unit_reads_state_then_registry(
    hass: HomeAssistant,
) -> None:
    """A cumulative backing is recognized from its state or registry entry."""
    stored = er.async_get(hass).async_get_or_create(
        "sensor",
        "test",
        "meter",
        capabilities={"state_class": SensorStateClass.TOTAL_INCREASING},
        unit_of_measurement=KWH,
    )
    hass.states.async_set(
        "sensor.live", "1", {"state_class": "total", "unit_of_measurement": "Wh"}
    )
    hass.states.async_set(
        "sensor.power", "1", {"state_class": "measurement", "unit_of_measurement": "W"}
    )

    assert cumulative_unit(hass, stored.entity_id) == KWH
    assert cumulative_unit(hass, "sensor.live") == UnitOfEnergy.WATT_HOUR
    assert cumulative_unit(hass, "sensor.power") is None
    assert cumulative_unit(hass, "sensor.missing") is None
