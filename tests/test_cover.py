"""Home Assistant runtime coverage for cover proxies."""

from typing import Any

from homeassistant.components.cover import CoverEntity
from homeassistant.components.cover.const import (
    ATTR_CURRENT_POSITION,
    ATTR_CURRENT_TILT_POSITION,
    ATTR_POSITION,
    DATA_COMPONENT,
    CoverDeviceClass,
    CoverEntityFeature,
    CoverService,
    CoverState,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN

_BASIC = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
_POSITIONAL = _BASIC | CoverEntityFeature.STOP | CoverEntityFeature.SET_POSITION
_POSITION = 42


class BackingCover(CoverEntity):
    """A cover exposing movement commands through the normal service path."""

    _attr_should_poll = False
    _attr_device_class = CoverDeviceClass.SHADE
    _attr_is_closed = True

    def __init__(self, entity_id: str, features: CoverEntityFeature) -> None:
        """Initialize the backing cover with its capabilities."""
        self.entity_id = entity_id
        self._attr_supported_features = features

    async def async_open_cover(self, **_kwargs: Any) -> None:
        """Start opening."""
        self._attr_is_closed = False
        self._attr_is_opening = True
        self.async_write_ha_state()

    async def async_close_cover(self, **_kwargs: Any) -> None:
        """Start closing."""
        self._attr_is_closing = True
        self.async_write_ha_state()

    async def async_stop_cover(self, **_kwargs: Any) -> None:
        """Stop moving."""
        self._attr_is_opening = self._attr_is_closing = False
        self.async_write_ha_state()

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Apply the requested position."""
        self._attr_current_cover_position = kwargs[ATTR_POSITION]
        self.async_write_ha_state()


async def test_cover_proxy_commands_and_rebind(hass: HomeAssistant) -> None:
    """Mirror movement, forward commands, and update controls after rebinding."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    device = await entry.runtime_data.async_create()
    backing = BackingCover(
        "cover.positional", _POSITIONAL | CoverEntityFeature.SET_TILT_POSITION
    )
    replacement = BackingCover("cover.basic", _BASIC)
    await hass.data[DATA_COMPONENT].async_add_entities([backing, replacement])
    proxy = await entry.runtime_data.async_create_proxy(
        device.id,
        platform="cover",
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    proxy_id = registry.async_get_entity_id("cover", DOMAIN, proxy.id)
    assert proxy_id is not None

    async def command(service: CoverService, **data: object) -> str:
        await hass.services.async_call(
            "cover", service, {**data, ATTR_ENTITY_ID: proxy_id}, blocking=True
        )
        await hass.async_block_till_done()
        state = hass.states.get(proxy_id)
        assert state is not None
        return state.state

    assert await command(CoverService.OPEN) == CoverState.OPENING
    assert await command(CoverService.STOP) == CoverState.OPEN
    assert await command(CoverService.CLOSE) == CoverState.CLOSING
    assert await command(CoverService.STOP) == CoverState.OPEN
    await command(CoverService.SET_POSITION, position=_POSITION)
    active = hass.states.get(proxy_id)
    assert active is not None
    assert active.attributes[ATTR_SUPPORTED_FEATURES] == _POSITIONAL
    assert active.attributes[ATTR_DEVICE_CLASS] == CoverDeviceClass.SHADE
    assert (
        active.attributes[ATTR_CURRENT_POSITION]
        == backing.current_cover_position
        == _POSITION
    )
    assert ATTR_CURRENT_TILT_POSITION not in active.attributes

    await entry.runtime_data.async_rebind_proxy(
        proxy.id,
        backing_entity_id=replacement.entity_id,
        backing_entity_registry_id=None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("cover", DOMAIN, proxy.id) == proxy_id
    assert await command(CoverService.OPEN) == CoverState.OPENING
    assert replacement.is_opening
    assert not backing.is_opening
    rebound = hass.states.get(proxy_id)
    assert rebound is not None
    assert rebound.attributes[ATTR_SUPPORTED_FEATURES] == _BASIC
    assert ATTR_CURRENT_POSITION not in rebound.attributes

    hass.states.async_remove(replacement.entity_id)
    await hass.async_block_till_done()
    missing = hass.states.get(proxy_id)
    assert missing is not None
    assert missing.state == STATE_UNAVAILABLE
