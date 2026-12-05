"""Resolve and monitor backing entities for proxy entities."""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
)

if TYPE_CHECKING:
    from .models import ProxyDefinition

type StateUpdateCallback = Callable[[State | None], None]


def resolve_backing_entity_id(
    hass: HomeAssistant,
    *,
    entity_registry_id: str | None,
    fallback_entity_id: str | None,
) -> str | None:
    """Resolve a backing reference to its current entity ID.

    A registry identity resolves through the entity registry and yields None once
    it no longer exists. Without one, the entity ID itself is the binding.
    """
    if entity_registry_id is None:
        return fallback_entity_id
    registry_entry = er.async_get(hass).async_get(entity_registry_id)
    return registry_entry.entity_id if registry_entry is not None else None


def backing_registry_entry(
    hass: HomeAssistant, definition: ProxyDefinition
) -> er.RegistryEntry | None:
    """Return the registry entry of a proxy's stored backing entity, if any.

    This is also the proxy's last backing entity while it is disconnected.
    """
    registry = er.async_get(hass)
    if definition.backing_entity_registry_id is not None:
        return registry.async_get(definition.backing_entity_registry_id)
    return registry.async_get(definition.backing_entity_id)


def recorded_backing_attributes(
    hass: HomeAssistant, definition: ProxyDefinition
) -> dict[str, Any]:
    """Return the device class, unit, and capabilities recorded for a backing entity.

    Entities keep these attributes while they are unavailable. A proxy without a
    backing state uses the registry's record of its (last) backing entity, so it
    keeps them too, also while it is disconnected.
    """
    if (entry := backing_registry_entry(hass, definition)) is None:
        return {}
    attributes = dict(entry.capabilities or {})
    if (device_class := entry.device_class or entry.original_device_class) is not None:
        attributes[ATTR_DEVICE_CLASS] = device_class
    if entry.unit_of_measurement is not None:
        attributes[ATTR_UNIT_OF_MEASUREMENT] = entry.unit_of_measurement
    return attributes


class BackingEntityResolver:
    """Resolve a backing entity and maintain its event subscriptions."""

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        entity_registry_id: str | None,
        fallback_entity_id: str | None,
        on_state_update: StateUpdateCallback,
    ) -> None:
        """Initialize a backing entity resolver.

        Without a registry ID and fallback entity ID, the resolver is unbound: it
        subscribes to nothing and always reports a missing backing state.
        """
        self._hass = hass
        self._entity_registry_id = entity_registry_id
        self._fallback_entity_id = fallback_entity_id
        self._on_state_update = on_state_update
        self._current_entity_id: str | None = None
        self._current_state: State | None = None
        self._registry_watch_entity_id: str | None = fallback_entity_id
        self._remove_state_listener: CALLBACK_TYPE | None = None
        self._remove_registry_listener: CALLBACK_TYPE | None = None
        self._started = False

    @classmethod
    def for_proxy(
        cls,
        hass: HomeAssistant,
        definition: ProxyDefinition,
        *,
        on_state_update: StateUpdateCallback,
    ) -> Self:
        """Create a resolver for a proxy's current binding, unbound if disconnected."""
        if not definition.bound:
            return cls(
                hass,
                entity_registry_id=None,
                fallback_entity_id=None,
                on_state_update=on_state_update,
            )
        return cls(
            hass,
            entity_registry_id=definition.backing_entity_registry_id,
            fallback_entity_id=definition.backing_entity_id,
            on_state_update=on_state_update,
        )

    @property
    def current_entity_id(self) -> str | None:
        """Return the currently resolved backing entity ID."""
        return self._current_entity_id

    @property
    def current_state(self) -> State | None:
        """Return the latest backing state, or None when missing."""
        return self._current_state

    @callback
    def async_start(self) -> None:
        """Resolve the backing entity and start monitoring it."""
        if self._started:
            return
        self._started = True
        self._async_refresh_binding()

    @callback
    def async_rebind(
        self,
        *,
        entity_registry_id: str | None,
        fallback_entity_id: str | None,
    ) -> None:
        """Replace the backing reference and subscriptions."""
        self._entity_registry_id = entity_registry_id
        self._fallback_entity_id = fallback_entity_id
        self._registry_watch_entity_id = fallback_entity_id
        if self._started:
            self._async_refresh_binding()

    @callback
    def async_stop(self) -> None:
        """Remove all subscriptions. Calling this repeatedly is safe."""
        if not self._started:
            return
        self._started = False
        self._async_remove_listeners()
        self._current_entity_id = None
        self._current_state = None

    @callback
    def _async_refresh_binding(self) -> None:
        """Resolve the source again and replace all subscriptions."""
        self._async_remove_listeners()
        resolved_entity_id = self._resolve_entity_id()
        self._current_entity_id = resolved_entity_id
        if resolved_entity_id is not None:
            self._registry_watch_entity_id = resolved_entity_id
            self._remove_state_listener = async_track_state_change_event(
                self._hass,
                resolved_entity_id,
                self._async_state_changed,
            )

        if self._registry_watch_entity_id is not None:
            self._remove_registry_listener = async_track_entity_registry_updated_event(
                self._hass,
                self._registry_watch_entity_id,
                self._async_registry_updated,
            )
        self._set_current_state(
            self._hass.states.get(resolved_entity_id)
            if resolved_entity_id is not None
            else None
        )

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        """Handle a backing entity state change."""
        self._set_current_state(event.data["new_state"])

    @callback
    def _async_registry_updated(
        self, _event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Resolve again after the backing registry entry changes."""
        self._async_refresh_binding()

    @callback
    def _set_current_state(self, state: State | None) -> None:
        """Store and publish the latest backing state."""
        self._current_state = state
        self._on_state_update(state)

    @callback
    def _resolve_entity_id(self) -> str | None:
        """Resolve the registry identity, or use an entity-ID-only binding."""
        return resolve_backing_entity_id(
            self._hass,
            entity_registry_id=self._entity_registry_id,
            fallback_entity_id=self._fallback_entity_id,
        )

    @callback
    def _async_remove_listeners(self) -> None:
        """Remove current state and registry subscriptions."""
        if self._remove_state_listener is not None:
            self._remove_state_listener()
            self._remove_state_listener = None
        if self._remove_registry_listener is not None:
            self._remove_registry_listener()
            self._remove_registry_listener = None
