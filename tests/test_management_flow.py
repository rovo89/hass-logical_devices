"""End-to-end tests of the native Configure flow and live proxy lifecycle."""

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import (
    ACTION_CREATE,
    ACTION_CREATE_PROXY,
    ACTION_DELETE_PROXY,
    ACTION_MODIFY,
    ACTION_MODIFY_PROXY,
    ACTION_REBIND_PROXY,
    ACTION_UNBIND_PROXY,
    CONF_ACTION,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_PROXY_ID,
    DOMAIN,
)


async def _configure(
    hass: HomeAssistant,
    entry_id: str,
    steps: list[tuple[str, dict[str, str]]],
) -> None:
    """Submit each expected form through Home Assistant's options flow manager."""
    options = hass.config_entries.options
    result = await options.async_init(entry_id)
    for step_id, inputs in steps:
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == step_id
        result = await options.async_configure(result["flow_id"], inputs)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    """Read a live entity's state."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def test_configure_creates_rebinds_and_deletes_live_proxy(
    hass: HomeAssistant,
) -> None:
    """Manage a live proxy entirely through the native Configure flow."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    entities = er.async_get(hass)
    original = entities.async_get_or_create("sensor", "test", "original")
    replacement = entities.async_get_or_create("sensor", "test", "replacement")
    hass.states.async_set(original.entity_id, "10")
    hass.states.async_set(replacement.entity_id, "20")

    await _configure(hass, entry.entry_id, [("init", {CONF_ACTION: ACTION_CREATE})])
    (device,) = entry.runtime_data.logical_devices
    devices = dr.async_get(hass)
    registry_device = devices.async_get_device_by_identifier(
        (DOMAIN, device.id), entry.entry_id
    )
    assert registry_device is not None
    select_device = [
        ("init", {CONF_ACTION: ACTION_MODIFY}),
        ("select_device", {CONF_DEVICE_ID: device.id}),
    ]

    await _configure(
        hass,
        entry.entry_id,
        [
            *select_device,
            ("device", {CONF_ACTION: ACTION_CREATE_PROXY}),
            ("create_proxy", {CONF_BACKING_ENTITY_ID: original.entity_id}),
        ],
    )
    (proxy,) = entry.runtime_data.proxies
    assert proxy.backing_entity_registry_id == original.id
    proxy_entity_id = entities.async_get_entity_id("sensor", DOMAIN, proxy.id)
    assert proxy_entity_id is not None
    registered_proxy = entities.async_get(proxy_entity_id)
    assert registered_proxy is not None
    assert registered_proxy.device_id == registry_device.id
    assert _state(hass, proxy_entity_id) == "10"

    select_proxy = [
        *select_device,
        ("device", {CONF_ACTION: ACTION_MODIFY_PROXY}),
        ("select_proxy", {CONF_PROXY_ID: proxy.id}),
    ]
    await _configure(
        hass,
        entry.entry_id,
        [
            *select_proxy,
            ("proxy", {CONF_ACTION: ACTION_REBIND_PROXY}),
            ("rebind_proxy_source", {CONF_BACKING_ENTITY_ID: replacement.entity_id}),
        ],
    )
    rebound = entry.runtime_data.get_proxy(proxy.id)
    assert rebound.backing_entity_registry_id == replacement.id
    assert entities.async_get_entity_id("sensor", DOMAIN, proxy.id) == proxy_entity_id
    rebound_registry = entities.async_get(proxy_entity_id)
    assert rebound_registry is not None
    assert rebound_registry.id == registered_proxy.id
    assert _state(hass, proxy_entity_id) == "20"

    hass.states.async_set(original.entity_id, "11")
    await hass.async_block_till_done()
    assert _state(hass, proxy_entity_id) == "20"
    hass.states.async_set(replacement.entity_id, "21")
    await hass.async_block_till_done()
    assert _state(hass, proxy_entity_id) == "21"

    await _configure(
        hass,
        entry.entry_id,
        [
            *select_proxy,
            ("proxy", {CONF_ACTION: ACTION_DELETE_PROXY}),
            ("delete_proxy", {}),
        ],
    )
    assert not entry.runtime_data.proxies
    assert entities.async_get(proxy_entity_id) is None
    assert devices.async_get(registry_device.id) == registry_device
    assert entities.async_get(original.entity_id) == original
    assert entities.async_get(replacement.entity_id) == replacement

    hass.states.async_set(replacement.entity_id, "22")
    await hass.async_block_till_done()
    assert hass.states.get(proxy_entity_id) is None
    assert _state(hass, original.entity_id) == "11"
    assert _state(hass, replacement.entity_id) == "22"


async def test_configure_disconnects_and_reconnects_live_proxy(
    hass: HomeAssistant,
) -> None:
    """A disconnected proxy stays unavailable until a backing entity is connected."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    entities = er.async_get(hass)
    first = entities.async_get_or_create("switch", "test", "first")
    second = entities.async_get_or_create("switch", "test", "second")
    hass.states.async_set(first.entity_id, "on")
    hass.states.async_set(second.entity_id, "off")

    await _configure(hass, entry.entry_id, [("init", {CONF_ACTION: ACTION_CREATE})])
    (device,) = entry.runtime_data.logical_devices
    select_device = [
        ("init", {CONF_ACTION: ACTION_MODIFY}),
        ("select_device", {CONF_DEVICE_ID: device.id}),
    ]
    await _configure(
        hass,
        entry.entry_id,
        [
            *select_device,
            ("device", {CONF_ACTION: ACTION_CREATE_PROXY}),
            ("create_proxy", {CONF_BACKING_ENTITY_ID: first.entity_id}),
        ],
    )
    (proxy,) = entry.runtime_data.proxies
    proxy_entity_id = entities.async_get_entity_id("switch", DOMAIN, proxy.id)
    assert proxy_entity_id is not None
    assert _state(hass, proxy_entity_id) == "on"

    select_proxy = [
        *select_device,
        ("device", {CONF_ACTION: ACTION_MODIFY_PROXY}),
        ("select_proxy", {CONF_PROXY_ID: proxy.id}),
    ]
    await _configure(
        hass,
        entry.entry_id,
        [*select_proxy, ("proxy", {CONF_ACTION: ACTION_UNBIND_PROXY})],
    )
    assert not entry.runtime_data.get_proxy(proxy.id).bound
    assert _state(hass, proxy_entity_id) == STATE_UNAVAILABLE

    hass.states.async_set(first.entity_id, "off")
    await hass.async_block_till_done()
    assert _state(hass, proxy_entity_id) == STATE_UNAVAILABLE

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, proxy_entity_id) == STATE_UNAVAILABLE

    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    for step_id, inputs in select_proxy:
        assert result["step_id"] == step_id
        result = await options.async_configure(result["flow_id"], inputs)
    assert result["step_id"] == "proxy"
    data_schema = result["data_schema"]
    assert data_schema is not None
    action_selector = next(iter(data_schema.schema.values()))
    assert action_selector.config["options"] == [
        {"value": "rebind_proxy", "label": "Connect backing entity"},
        {"value": "delete_proxy", "label": "Delete Proxied Entity"},
    ]
    result = await options.async_configure(
        result["flow_id"], {CONF_ACTION: ACTION_REBIND_PROXY}
    )
    assert result["step_id"] == "rebind_proxy_source"
    result = await options.async_configure(
        result["flow_id"], {CONF_BACKING_ENTITY_ID: second.entity_id}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    reconnected = entry.runtime_data.get_proxy(proxy.id)
    assert reconnected.bound
    assert reconnected.backing_entity_registry_id == second.id
    assert entities.async_get_entity_id("switch", DOMAIN, proxy.id) == proxy_entity_id
    assert _state(hass, proxy_entity_id) == "off"
    hass.states.async_set(second.entity_id, "on")
    await hass.async_block_till_done()
    assert _state(hass, proxy_entity_id) == "on"
