"""Tasmota-like smart plugs as backing devices for tests."""

from dataclasses import dataclass
from typing import Any

from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry


@dataclass(frozen=True)
class Plug:
    """A Tasmota-like smart plug: one backing device with a relay and a meter."""

    device_id: str
    relay: str
    power: str
    voltage: str
    energy_total: str
    energy_today: str


def add_plug(
    hass: HomeAssistant,
    mac: str,
    slug: str,
    *,
    relay_name: str | None = None,
    relays: int = 1,
) -> Plug:
    """Register a smart plug as Tasmota does, with its states."""
    backing = MockConfigEntry(domain="tasmota")
    backing.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=backing.entry_id,
        identifiers={("tasmota", mac)},
        name=f"Plug {slug}",
    )
    registry = er.async_get(hass)

    def add(domain: str, unique_id: str, object_id: str, **kwargs: Any) -> str:
        return registry.async_get_or_create(
            domain,
            "tasmota",
            f"{mac}_{unique_id}",
            config_entry=backing,
            device_id=device.id,
            suggested_object_id=f"{slug}_{object_id}",
            **kwargs,
        ).entity_id

    relay_ids = [
        add(
            "switch",
            f"switch_relay_{index}",
            f"relay_{index}",
            original_name=relay_name,
        )
        for index in range(relays)
    ]
    power = add(
        "sensor",
        "sensor_sensor_ENERGY_Power",
        "energy_power",
        original_name="ENERGY Power",
        original_device_class="power",
        unit_of_measurement="W",
        capabilities={"state_class": "measurement"},
    )
    voltage = add(
        "sensor",
        "sensor_sensor_ENERGY_Voltage",
        "energy_voltage",
        original_name="ENERGY Voltage",
        original_device_class="voltage",
        unit_of_measurement="V",
        capabilities={"state_class": "measurement"},
    )
    energy_total = add(
        "sensor",
        "sensor_sensor_ENERGY_Total",
        "energy_total",
        original_name="ENERGY Total",
        original_device_class="energy",
        unit_of_measurement="kWh",
        capabilities={"state_class": "total"},
    )
    energy_today = add(
        "sensor",
        "sensor_sensor_ENERGY_Today",
        "energy_today",
        original_name="ENERGY Today",
        original_device_class="energy",
        unit_of_measurement="kWh",
        capabilities={"state_class": "total_increasing"},
    )
    plug = Plug(device.id, relay_ids[0], power, voltage, energy_total, energy_today)
    for relay in relay_ids:
        hass.states.async_set(relay, STATE_OFF)
    set_plug(hass, plug, power=0.0, energy=100.0)
    return plug


def set_plug(hass: HomeAssistant, plug: Plug, *, power: float, energy: float) -> None:
    """Report a plug's power and its energy counter."""
    hass.states.async_set(
        plug.power,
        str(power),
        {
            "device_class": "power",
            "state_class": "measurement",
            "unit_of_measurement": "W",
        },
    )
    hass.states.async_set(
        plug.energy_total,
        str(energy),
        {
            "device_class": "energy",
            "state_class": "total",
            "unit_of_measurement": "kWh",
        },
    )
