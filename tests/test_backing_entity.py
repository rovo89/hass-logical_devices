"""Tests for backing entity resolution and subscriptions."""

from dataclasses import dataclass
from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.backing_entity import BackingEntityResolver
from custom_components.logical_devices.models import ProxyDefinition

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FakeRegistryEntry:
    """Minimal registry entry used by resolver tests."""

    entity_id: str


class FakeEntityRegistry:
    """Minimal mutable entity registry used by resolver tests."""

    def __init__(self, entry: FakeRegistryEntry | None = None) -> None:
        """Initialize the fake registry."""
        self.entry = entry

    def async_get(self, _entity_registry_id: str) -> FakeRegistryEntry | None:
        """Return the configured entry."""
        return self.entry


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


async def test_fallback_binding_tracks_state_changes(tmp_path: Path) -> None:
    """An entity-ID-only binding resolves and receives state changes."""
    hass = _hass(tmp_path)
    updates: list[State | None] = []
    hass.states.async_set("sensor.source", "1")
    resolver = BackingEntityResolver(
        hass,
        entity_registry_id=None,
        fallback_entity_id="sensor.source",
        on_state_update=updates.append,
    )

    resolver.async_start()
    hass.states.async_set("sensor.source", "2")
    await hass.async_block_till_done()

    assert resolver.current_entity_id == "sensor.source"
    assert resolver.current_state is not None
    assert resolver.current_state.state == "2"
    assert [state.state if state is not None else None for state in updates] == [
        "1",
        "2",
    ]


async def test_registry_binding_follows_entity_rename(tmp_path: Path) -> None:
    """A registry-backed binding replaces subscriptions after a rename."""
    hass = _hass(tmp_path)
    registry = FakeEntityRegistry(FakeRegistryEntry("sensor.old_name"))
    updates: list[State | None] = []
    hass.states.async_set("sensor.old_name", "old")
    hass.states.async_set("sensor.new_name", "new")

    with patch.object(er, "async_get", return_value=registry):
        resolver = BackingEntityResolver(
            hass,
            entity_registry_id="registry-id",
            fallback_entity_id="sensor.old_name",
            on_state_update=updates.append,
        )
        resolver.async_start()
        registry.entry = FakeRegistryEntry("sensor.new_name")
        event_data: er.EventEntityRegistryUpdatedData = {
            "action": "update",
            "entity_id": "sensor.new_name",
            "old_entity_id": "sensor.old_name",
            "changes": {"entity_id": "sensor.old_name"},
        }
        hass.bus.async_fire_internal(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            event_data,
        )
        await hass.async_block_till_done()
        hass.states.async_set("sensor.old_name", "ignored")
        hass.states.async_set("sensor.new_name", "updated")
        await hass.async_block_till_done()

    assert resolver.current_entity_id == "sensor.new_name"
    assert resolver.current_state is not None
    assert resolver.current_state.state == "updated"
    assert updates[-1] is resolver.current_state
    assert all(state is None or state.state != "ignored" for state in updates)


async def test_missing_registry_binding_is_unavailable(tmp_path: Path) -> None:
    """A missing authoritative registry entry does not expose stale fallback state."""
    hass = _hass(tmp_path)
    registry = FakeEntityRegistry()
    updates: list[State | None] = []
    hass.states.async_set("sensor.last_known", "stale")

    with patch.object(er, "async_get", return_value=registry):
        resolver = BackingEntityResolver(
            hass,
            entity_registry_id="missing-registry-id",
            fallback_entity_id="sensor.last_known",
            on_state_update=updates.append,
        )
        resolver.async_start()

    assert resolver.current_entity_id is None
    assert resolver.current_state is None
    assert updates == [None]


async def test_rebind_replaces_state_subscription(tmp_path: Path) -> None:
    """Rebinding stops old events and starts tracking the new source."""
    hass = _hass(tmp_path)
    updates: list[State | None] = []
    hass.states.async_set("sensor.first", "first")
    hass.states.async_set("sensor.second", "second")
    resolver = BackingEntityResolver(
        hass,
        entity_registry_id=None,
        fallback_entity_id="sensor.first",
        on_state_update=updates.append,
    )
    resolver.async_start()

    resolver.async_rebind(
        entity_registry_id=None,
        fallback_entity_id="sensor.second",
    )
    hass.states.async_set("sensor.first", "ignored")
    hass.states.async_set("sensor.second", "updated")
    await hass.async_block_till_done()

    assert resolver.current_entity_id == "sensor.second"
    assert resolver.current_state is not None
    assert resolver.current_state.state == "updated"
    assert all(state is None or state.state != "ignored" for state in updates)


async def test_stop_is_idempotent_and_removes_listeners(tmp_path: Path) -> None:
    """Stopping repeatedly removes subscriptions without publishing more updates."""
    hass = _hass(tmp_path)
    updates: list[State | None] = []
    resolver = BackingEntityResolver(
        hass,
        entity_registry_id=None,
        fallback_entity_id="sensor.source",
        on_state_update=updates.append,
    )
    resolver.async_start()
    resolver.async_stop()
    resolver.async_stop()
    update_count = len(updates)

    hass.states.async_set("sensor.source", "ignored")
    await hass.async_block_till_done()

    assert resolver.current_entity_id is None
    assert resolver.current_state is None
    assert len(updates) == update_count


def _proxy_definition(*, bound: bool) -> ProxyDefinition:
    """Create a sensor proxy definition referencing sensor.source."""
    return ProxyDefinition(
        id="proxy",
        logical_device_id="device",
        platform="sensor",
        backing_entity_id="sensor.source",
        bound=bound,
    )


async def test_proxy_resolver_uses_the_stored_binding(tmp_path: Path) -> None:
    """A bound proxy resolves and follows its stored backing entity."""
    hass = _hass(tmp_path)
    updates: list[State | None] = []
    hass.states.async_set("sensor.source", "1")
    resolver = BackingEntityResolver.for_proxy(
        hass,
        _proxy_definition(bound=True),
        on_state_update=updates.append,
    )

    resolver.async_start()
    hass.states.async_set("sensor.source", "2")
    await hass.async_block_till_done()

    assert resolver.current_entity_id == "sensor.source"
    assert [state.state if state is not None else None for state in updates] == [
        "1",
        "2",
    ]
    resolver.async_stop()


async def test_unbound_proxy_resolver_ignores_its_last_source(tmp_path: Path) -> None:
    """A disconnected proxy resolves nothing and never subscribes."""
    hass = _hass(tmp_path)
    updates: list[State | None] = []
    hass.states.async_set("sensor.source", "1")
    resolver = BackingEntityResolver.for_proxy(
        hass,
        _proxy_definition(bound=False),
        on_state_update=updates.append,
    )

    resolver.async_start()
    hass.states.async_set("sensor.source", "2")
    await hass.async_block_till_done()

    assert resolver.current_entity_id is None
    assert resolver.current_state is None
    assert updates == [None]
    resolver.async_stop()
    resolver.async_stop()
