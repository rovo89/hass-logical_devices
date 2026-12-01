"""Home Assistant runtime coverage for button proxies."""

from homeassistant.components.button import SERVICE_PRESS, ButtonEntity
from homeassistant.components.button.const import DATA_COMPONENT
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN


class BackingButton(ButtonEntity):
    """Count presses handled by a backing button."""

    _attr_should_poll = False

    def __init__(self, unique_id: str) -> None:
        """Initialize the test button."""
        self._attr_unique_id = unique_id
        self._attr_name = unique_id
        self.presses = 0

    async def async_press(self) -> None:
        """Record a press."""
        self.presses += 1


async def test_button_press_follows_registry_rename_and_rebind(
    hass: HomeAssistant,
) -> None:
    """Forward each press once and track whether the backing button exists."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    device = await entry.runtime_data.async_create()
    backing = BackingButton("first_action")
    replacement = BackingButton("second_action")
    await hass.data[DATA_COMPONENT].async_add_entities([backing, replacement])
    registry = er.async_get(hass)
    source = registry.async_get(backing.entity_id)
    assert source is not None

    proxy = await entry.runtime_data.async_create_proxy(
        device.id,
        platform="button",
        backing_entity_id=source.entity_id,
        backing_entity_registry_id=source.id,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    proxy_id = registry.async_get_entity_id("button", DOMAIN, proxy.id)
    assert proxy_id is not None
    initial = hass.states.get(proxy_id)
    assert initial is not None
    assert initial.state == STATE_UNKNOWN

    async def press_proxy() -> None:
        await hass.services.async_call(
            "button", SERVICE_PRESS, {ATTR_ENTITY_ID: proxy_id}, blocking=True
        )

    await press_proxy()
    assert backing.presses == 1

    registry.async_update_entity(
        source.entity_id, new_entity_id="button.renamed_action"
    )
    await hass.async_block_till_done()
    assert backing.entity_id == "button.renamed_action"
    await press_proxy()
    assert (backing.presses, replacement.presses) == (2, 0)

    await entry.runtime_data.async_rebind_proxy(
        proxy.id,
        backing_entity_id=replacement.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("button", DOMAIN, proxy.id) == proxy_id
    await press_proxy()
    assert (backing.presses, replacement.presses) == (2, 1)

    hass.states.async_remove(replacement.entity_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
