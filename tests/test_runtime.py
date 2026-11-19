"""Integration tests using Home Assistant's real config-entry runtime."""

from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.manager import STORAGE_VERSION
from custom_components.logical_devices.models import (
    IntegrationData,
    LogicalDevice,
    ProxyDefinition,
)

CONFIG_ENTRY_ID = "runtime-test-entry"
LOGICAL_DEVICE_ID = "water-pump"
PROXY_ID = "voltage-proxy"


async def test_sensor_proxy_survives_real_config_entry_reload(
    hass: HomeAssistant,
) -> None:
    """A persisted sensor loads, tracks state, and preserves identity on reload."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID, name="Water Pump"),),
        proxies=(
            ProxyDefinition(
                id=PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                name="Voltage",
                platform="sensor",
                backing_entity_id="sensor.backing_voltage",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, str | None]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    hass.states.async_set(
        "sensor.backing_voltage",
        "118.27",
        {
            ATTR_DEVICE_CLASS: "voltage",
            ATTR_UNIT_OF_MEASUREMENT: "V",
        },
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    proxy_entity_id = entity_registry.async_get_entity_id(
        Platform.SENSOR,
        DOMAIN,
        PROXY_ID,
    )
    assert proxy_entity_id is not None
    registry_entry = entity_registry.async_get(proxy_entity_id)
    assert registry_entry is not None
    assert registry_entry.unique_id == PROXY_ID
    assert registry_entry.original_name == "Voltage"

    device_registry = dr.async_get(hass)
    logical_device = device_registry.async_get_device_by_identifier(
        (DOMAIN, LOGICAL_DEVICE_ID),
        entry.entry_id,
    )
    assert logical_device is not None
    assert logical_device.name == "Water Pump"
    assert registry_entry.device_id == logical_device.id

    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert proxy_state.state == "118.27"
    assert proxy_state.attributes[ATTR_DEVICE_CLASS] == "voltage"
    assert proxy_state.attributes[ATTR_UNIT_OF_MEASUREMENT] == "V"

    hass.states.async_set(
        "sensor.backing_voltage",
        "119.05",
        {
            ATTR_DEVICE_CLASS: "voltage",
            ATTR_UNIT_OF_MEASUREMENT: "V",
        },
    )
    await hass.async_block_till_done()
    updated_state = hass.states.get(proxy_entity_id)
    assert updated_state is not None
    assert updated_state.state == "119.05"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    unloaded_state = hass.states.get(proxy_entity_id)
    assert unloaded_state is not None
    assert unloaded_state.state == STATE_UNAVAILABLE
    assert unloaded_state.attributes["restored"] is True

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, PROXY_ID)
        == proxy_entity_id
    )
    reloaded_state = hass.states.get(proxy_entity_id)
    assert reloaded_state is not None
    assert reloaded_state.state == "119.05"
