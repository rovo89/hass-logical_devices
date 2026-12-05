"""Tests for the backing entity rules shared by the flow and the WebSocket API."""

import json
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.backing_validation import (
    ERROR_INVALID_BACKING_ENTITY,
    ERROR_INVALID_RUNNING_TOTAL_BACKING,
    SUPPORTED_PROXY_DOMAINS,
    BackingValidationError,
    InvalidBackingEntityError,
    InvalidRunningTotalBackingError,
    is_valid_rebind,
    proxy_platform,
    validate_new_proxy,
    validate_rebind,
)
from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.manager import BackingRef, NewProxy
from custom_components.logical_devices.models import (
    SUPPORTED_PROXY_PLATFORMS,
    ProxyDefinition,
)

STRINGS = Path(__file__).parents[1] / "custom_components/logical_devices/strings.json"


def _meter(
    hass: HomeAssistant,
    entity_id: str,
    *,
    unit: str | None = "kWh",
    state_class: str | None = "total_increasing",
) -> None:
    """Report a sensor state with a unit and a state class."""
    attributes = {
        key: value
        for key, value in (
            ("unit_of_measurement", unit),
            ("state_class", state_class),
        )
        if value is not None
    }
    hass.states.async_set(entity_id, "1", attributes)


def _proxy(platform: str, *, running_total_unit: str | None = None) -> ProxyDefinition:
    """Create the definition of a proxy that is backed by an entity."""
    return ProxyDefinition.from_dict(
        {
            "id": "proxy-id",
            "logical_device_id": "device-id",
            "platform": platform,
            "backing_entity_id": f"{platform}.old",
            "backing_entity_registry_id": None,
            "running_total": running_total_unit is not None,
            "running_total_unit": running_total_unit,
        }
    )


def test_every_supported_platform_is_a_proxy_domain() -> None:
    """The domains that can back a proxy are the proxy platforms."""
    assert set(SUPPORTED_PROXY_DOMAINS) == SUPPORTED_PROXY_PLATFORMS
    assert proxy_platform("climate.heating") == "climate"
    assert proxy_platform("lock.front_door") is None
    assert proxy_platform("sensor") == "sensor"


def test_error_codes_are_translated_flow_errors() -> None:
    """The flow shows the code of a validation error as its form error."""
    errors = json.loads(STRINGS.read_text())["options"]["error"]

    assert InvalidBackingEntityError.code == ERROR_INVALID_BACKING_ENTITY
    assert InvalidRunningTotalBackingError.code == ERROR_INVALID_RUNNING_TOTAL_BACKING
    assert {ERROR_INVALID_BACKING_ENTITY, ERROR_INVALID_RUNNING_TOTAL_BACKING} <= set(
        errors
    )
    assert issubclass(InvalidBackingEntityError, BackingValidationError)
    assert issubclass(InvalidRunningTotalBackingError, BackingValidationError)


async def test_new_proxy_keeps_the_registry_identity_of_the_entity(
    hass: HomeAssistant,
) -> None:
    """A registry entity is referenced by its identity as well as its entity ID."""
    entity = er.async_get(hass).async_get_or_create("switch", "test", "relay")

    assert validate_new_proxy(hass, entity.entity_id) == NewProxy(
        platform="switch", backing=BackingRef(entity.entity_id, entity.id)
    )
    assert not validate_new_proxy(hass, entity.entity_id, bound=False).bound


async def test_new_proxy_accepts_an_entity_that_only_has_a_state(
    hass: HomeAssistant,
) -> None:
    """Entities without a registry entry are bound by their entity ID alone."""
    hass.states.async_set("binary_sensor.legacy", "on")

    assert validate_new_proxy(hass, "binary_sensor.legacy") == NewProxy(
        platform="binary_sensor", backing=BackingRef("binary_sensor.legacy", None)
    )


@pytest.mark.parametrize(
    "entity_id",
    ["lock.front_door", "sensor", "sensor.missing", "not an entity", ""],
)
async def test_new_proxy_rejects_unsupported_and_missing_entities(
    hass: HomeAssistant, entity_id: str
) -> None:
    """Only existing entities of the proxy platforms can back a proxy."""
    hass.states.async_set("lock.front_door", "locked")

    with pytest.raises(InvalidBackingEntityError) as error:
        validate_new_proxy(hass, entity_id)

    assert error.value.code == "invalid_backing_entity"
    assert entity_id in str(error.value)


async def test_a_proxy_cannot_back_a_proxy(hass: HomeAssistant) -> None:
    """Proxy-to-proxy mappings are rejected."""
    proxy = er.async_get(hass).async_get_or_create("sensor", DOMAIN, "proxy-id")
    proxy_definition = _proxy("sensor")

    with pytest.raises(InvalidBackingEntityError, match="another proxy"):
        validate_new_proxy(hass, proxy.entity_id)
    with pytest.raises(InvalidBackingEntityError, match="another proxy"):
        validate_rebind(hass, proxy_definition, proxy.entity_id)


@pytest.mark.parametrize(
    ("unit", "state_class"),
    [("kWh", "total"), ("kWh", "total_increasing"), ("Wh", "total_increasing")],
)
async def test_a_running_total_takes_the_unit_of_a_cumulative_sensor(
    hass: HomeAssistant, unit: str, state_class: str
) -> None:
    """The running total counts in the unit that its backing sensor has."""
    _meter(hass, "sensor.meter", unit=unit, state_class=state_class)

    proxy = validate_new_proxy(hass, "sensor.meter", running_total=True)

    assert proxy.running_total_unit == unit
    assert validate_new_proxy(hass, "sensor.meter").running_total_unit is None


async def test_a_running_total_can_use_what_the_registry_knows(
    hass: HomeAssistant,
) -> None:
    """A sensor that has no state yet is cumulative by its registered capabilities."""
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        "test",
        "meter",
        unit_of_measurement="kWh",
        capabilities={"state_class": "total"},
    )

    proxy = validate_new_proxy(hass, entity.entity_id, running_total=True)

    assert proxy.running_total_unit == "kWh"


@pytest.mark.parametrize(
    ("entity_id", "unit", "state_class"),
    [
        ("sensor.power", "W", "measurement"),
        ("sensor.unitless", None, "total"),
        ("sensor.classless", "kWh", None),
        ("switch.relay", None, None),
    ],
)
async def test_a_running_total_needs_a_cumulative_sensor(
    hass: HomeAssistant, entity_id: str, unit: str | None, state_class: str | None
) -> None:
    """Any other entity cannot keep a running total."""
    if entity_id.startswith("sensor."):
        _meter(hass, entity_id, unit=unit, state_class=state_class)
    else:
        hass.states.async_set(entity_id, "on")

    with pytest.raises(InvalidRunningTotalBackingError) as error:
        validate_new_proxy(hass, entity_id, running_total=True)

    assert error.value.code == "invalid_running_total_backing"
    # Without a running total the same entity is fine.
    assert validate_new_proxy(hass, entity_id).backing.entity_id == entity_id


async def test_rebinding_keeps_the_platform(hass: HomeAssistant) -> None:
    """A proxy only moves to another entity of its own platform."""
    hass.states.async_set("switch.other", "on")
    hass.states.async_set("sensor.other", "1")
    proxy = _proxy("switch")

    assert validate_rebind(hass, proxy, "switch.other") == BackingRef("switch.other")
    for entity_id in ("sensor.other", "switch.missing", "lock.other", "switch"):
        with pytest.raises(InvalidBackingEntityError):
            validate_rebind(hass, proxy, entity_id)
        assert not is_valid_rebind(hass, proxy, entity_id)
    assert is_valid_rebind(hass, proxy, "switch.other")


async def test_rebinding_a_running_total_needs_a_convertible_cumulative_sensor(
    hass: HomeAssistant,
) -> None:
    """A running total continues only from a sensor whose unit converts."""
    proxy = _proxy("sensor", running_total_unit="kWh")
    _meter(hass, "sensor.same", unit="kWh", state_class="total")
    _meter(hass, "sensor.smaller", unit="Wh")
    _meter(hass, "sensor.power", unit="W", state_class="measurement")
    _meter(hass, "sensor.water", unit="m³")
    _meter(hass, "sensor.classless", unit="kWh", state_class=None)
    hass.states.async_set("sensor.unitless", "1", {"state_class": "total"})

    assert validate_rebind(hass, proxy, "sensor.same") == BackingRef("sensor.same")
    assert validate_rebind(hass, proxy, "sensor.smaller") == BackingRef(
        "sensor.smaller"
    )
    for entity_id in (
        "sensor.power",
        "sensor.water",
        "sensor.classless",
        "sensor.unitless",
    ):
        with pytest.raises(InvalidRunningTotalBackingError, match="kWh"):
            validate_rebind(hass, proxy, entity_id)
        assert not is_valid_rebind(hass, proxy, entity_id)
    # A proxy that mirrors its backing entity takes any sensor.
    assert is_valid_rebind(hass, _proxy("sensor"), "sensor.power")
