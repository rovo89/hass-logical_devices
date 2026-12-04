"""End-to-end tests of running-total sensor proxies through Configure."""

from typing import Any

import pytest
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import (
    ACTION_CREATE,
    ACTION_CREATE_PROXY,
    ACTION_MODIFY,
    ACTION_MODIFY_PROXY,
    ACTION_REBIND_PROXY,
    ACTION_UNBIND_PROXY,
    CONF_ACTION,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_PROXY_ID,
    CONF_RUNNING_TOTAL,
    DOMAIN,
)

KWH = UnitOfEnergy.KILO_WATT_HOUR


async def _submit(
    hass: HomeAssistant,
    entry_id: str,
    steps: list[tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Submit forms in order and return the final flow result."""
    options = hass.config_entries.options
    result: Any = await options.async_init(entry_id)
    for step_id, inputs in steps:
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == step_id
        result = await options.async_configure(result["flow_id"], inputs)
    await hass.async_block_till_done()
    return dict(result)


def _meter(
    hass: HomeAssistant,
    entity_id: str,
    value: str,
    *,
    unit: str = KWH,
    state_class: str = SensorStateClass.TOTAL_INCREASING,
) -> None:
    """Set a backing meter reading."""
    hass.states.async_set(
        entity_id,
        value,
        {"state_class": state_class, "unit_of_measurement": unit},
    )


async def _total(hass: HomeAssistant, entity_id: str) -> float | str:
    """Return the proxy's running total, or its non-numeric state."""
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    try:
        return float(state.state)
    except ValueError:
        return state.state


class _Setup:
    """A logical device with a running-total proxy on meter_a."""

    def __init__(self, hass: HomeAssistant, entry: MockConfigEntry) -> None:
        """Record the shared fixtures."""
        self.hass = hass
        self.entry = entry
        entities = er.async_get(hass)
        self.meter_a = entities.async_get_or_create("sensor", "test", "a").entity_id
        self.meter_b = entities.async_get_or_create("sensor", "test", "b").entity_id
        self.meter_wh = entities.async_get_or_create("sensor", "test", "wh").entity_id
        self.power = entities.async_get_or_create("sensor", "test", "power").entity_id
        self.device_id = ""
        self.proxy_id = ""
        self.proxy_entity_id = ""

    @property
    def select_device(self) -> list[tuple[str, dict[str, Any]]]:
        """Return the steps selecting the logical device."""
        return [
            ("init", {CONF_ACTION: ACTION_MODIFY}),
            ("select_device", {CONF_DEVICE_ID: self.device_id}),
        ]

    @property
    def select_proxy(self) -> list[tuple[str, dict[str, Any]]]:
        """Return the steps selecting the running-total proxy."""
        return [
            *self.select_device,
            ("device", {CONF_ACTION: ACTION_MODIFY_PROXY}),
            ("select_proxy", {CONF_PROXY_ID: self.proxy_id}),
        ]

    async def rebind(self, entity_id: str) -> dict[str, Any]:
        """Rebind or connect the proxy to entity_id."""
        return await _submit(
            self.hass,
            self.entry.entry_id,
            [
                *self.select_proxy,
                ("proxy", {CONF_ACTION: ACTION_REBIND_PROXY}),
                ("rebind_proxy_source", {CONF_BACKING_ENTITY_ID: entity_id}),
            ],
        )


@pytest.fixture
async def setup(hass: HomeAssistant) -> _Setup:
    """Create a logical device with a running total on a 100 kWh meter."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    fixture = _Setup(hass, entry)
    _meter(hass, fixture.meter_a, "100")
    _meter(hass, fixture.meter_b, "200")
    _meter(hass, fixture.meter_wh, "200000", unit=UnitOfEnergy.WATT_HOUR)
    _meter(hass, fixture.power, "8", unit="W", state_class=SensorStateClass.MEASUREMENT)

    await _submit(hass, entry.entry_id, [("init", {CONF_ACTION: ACTION_CREATE})])
    (device,) = entry.runtime_data.logical_devices
    fixture.device_id = device.id
    result = await _submit(
        hass,
        entry.entry_id,
        [
            *fixture.select_device,
            ("device", {CONF_ACTION: ACTION_CREATE_PROXY}),
            (
                "create_proxy",
                {CONF_BACKING_ENTITY_ID: fixture.meter_a, CONF_RUNNING_TOTAL: True},
            ),
        ],
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    (proxy,) = entry.runtime_data.proxies
    assert proxy.running_total
    assert proxy.running_total_unit == KWH
    fixture.proxy_id = proxy.id
    proxy_entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, proxy.id)
    assert proxy_entity_id is not None
    fixture.proxy_entity_id = proxy_entity_id
    return fixture


async def test_running_total_continues_across_bindings_and_restarts(
    setup: _Setup,
) -> None:
    """The total counts only while bound and never jumps on rebinding."""
    hass = setup.hass
    proxy = setup.proxy_entity_id
    assert await _total(hass, proxy) == 0
    state = hass.states.get(proxy)
    assert state is not None
    assert state.attributes["state_class"] == SensorStateClass.TOTAL
    assert state.attributes["unit_of_measurement"] == KWH
    assert state.attributes["last_reset"]

    _meter(hass, setup.meter_a, "103")
    assert await _total(hass, proxy) == pytest.approx(3)

    assert (await setup.rebind(setup.meter_b))["type"] == FlowResultType.CREATE_ENTRY
    assert await _total(hass, proxy) == pytest.approx(3)
    _meter(hass, setup.meter_b, "201.5")
    assert await _total(hass, proxy) == pytest.approx(4.5)

    await _submit(
        hass,
        setup.entry.entry_id,
        [*setup.select_proxy, ("proxy", {CONF_ACTION: ACTION_UNBIND_PROXY})],
    )
    assert await _total(hass, proxy) == STATE_UNAVAILABLE
    _meter(hass, setup.meter_a, "150")
    assert await _total(hass, proxy) == STATE_UNAVAILABLE

    await setup.rebind(setup.meter_a)
    assert await _total(hass, proxy) == pytest.approx(4.5)
    _meter(hass, setup.meter_a, "151")
    assert await _total(hass, proxy) == pytest.approx(5.5)

    assert await hass.config_entries.async_unload(setup.entry.entry_id)
    _meter(hass, setup.meter_a, "152")
    assert await hass.config_entries.async_setup(setup.entry.entry_id)
    assert await _total(hass, proxy) == pytest.approx(6.5)

    await setup.rebind(setup.meter_wh)
    assert await _total(hass, proxy) == pytest.approx(6.5)
    _meter(hass, setup.meter_wh, "200500", unit=UnitOfEnergy.WATT_HOUR)
    assert await _total(hass, proxy) == pytest.approx(7)


async def test_running_total_requires_a_cumulative_backing(setup: _Setup) -> None:
    """Creating or rebinding a running total rejects unsuitable backings."""
    hass = setup.hass
    switch = er.async_get(hass).async_get_or_create("switch", "test", "relay")
    hass.states.async_set(switch.entity_id, "on")

    for backing in (setup.power, switch.entity_id):
        result = await _submit(
            hass,
            setup.entry.entry_id,
            [
                *setup.select_device,
                ("device", {CONF_ACTION: ACTION_CREATE_PROXY}),
                (
                    "create_proxy",
                    {CONF_BACKING_ENTITY_ID: backing, CONF_RUNNING_TOTAL: True},
                ),
            ],
        )
        assert result["type"] == FlowResultType.FORM
        assert result["errors"] == {"base": "invalid_running_total_backing"}

    result = await setup.rebind(setup.power)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_running_total_backing"}
    assert len(setup.entry.runtime_data.proxies) == 1
    assert setup.entry.runtime_data.get_proxy(setup.proxy_id).bound
