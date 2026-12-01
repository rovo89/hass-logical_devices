"""Home Assistant runtime coverage for select proxies."""

from homeassistant.components.select import ATTR_OPTIONS, SelectEntity
from homeassistant.components.select.const import DATA_COMPONENT
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_OPTION,
    SERVICE_SELECT_OPTION,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN


class BackingSelect(SelectEntity):
    """Select with replaceable choices."""

    def __init__(self, entity_id: str, options: list[str]) -> None:
        """Set the initial choices."""
        self.entity_id = entity_id
        self._attr_should_poll = False
        self._attr_options = options
        self._attr_current_option = options[0]

    def replace_options(self, options: list[str]) -> None:
        """Publish new choices while keeping the current selection."""
        self._attr_options = options
        self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        """Apply a selection."""
        self._attr_current_option = option
        self.async_write_ha_state()


async def test_select_tracks_options_and_commands_after_rebind(
    hass: HomeAssistant,
) -> None:
    """Mirror option-only updates and redirect commands after a rebind."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    manager = entry.runtime_data
    device = await manager.async_create()
    backing = BackingSelect("select.first_mode", ["eco", "comfort"])
    replacement = BackingSelect("select.other_mode", ["auto", "manual"])
    await hass.data[DATA_COMPONENT].async_add_entities([backing, replacement])

    proxy = await manager.async_create_proxy(
        device.id,
        platform="select",
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    proxy_id = registry.async_get_entity_id("select", DOMAIN, proxy.id)
    assert proxy_id is not None
    initial = hass.states.get(proxy_id)
    assert initial is not None
    assert initial.state == "eco"
    assert initial.attributes[ATTR_OPTIONS] == ["eco", "comfort"]

    backing.replace_options(["eco", "boost"])
    await hass.async_block_till_done()
    updated = hass.states.get(proxy_id)
    assert updated is not None
    assert updated.state == "eco"
    assert updated.attributes[ATTR_OPTIONS] == ["eco", "boost"]

    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: proxy_id, ATTR_OPTION: "boost"},
        blocking=True,
    )
    assert backing.current_option == "boost"

    await entry.runtime_data.async_rebind_proxy(
        proxy.id,
        backing_entity_id=replacement.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("select", DOMAIN, proxy.id) == proxy_id
    rebound = hass.states.get(proxy_id)
    assert rebound is not None
    assert rebound.state == "auto"
    assert rebound.attributes[ATTR_OPTIONS] == ["auto", "manual"]

    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: proxy_id, ATTR_OPTION: "manual"},
        blocking=True,
    )
    assert replacement.current_option == "manual"
    assert backing.current_option == "boost"

    hass.states.async_remove(replacement.entity_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
    assert missing.attributes[ATTR_OPTIONS] == []
