"""Home Assistant-native initial names for proxy entities."""

from typing import TYPE_CHECKING

from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

if TYPE_CHECKING:
    from .models import ProxyDefinition


def resolve_proxy_name(hass: HomeAssistant, definition: ProxyDefinition) -> str:
    """Build a proxy name from its backing entity and optional backing device."""
    registry_entry: er.RegistryEntry | None = None
    if definition.backing_entity_registry_id is not None:
        try:
            registry = er.async_get(hass)
            registry_entry = registry.async_get(definition.backing_entity_registry_id)
        except RuntimeError:
            pass

    entity_name = (
        registry_entry.entity_name
        if registry_entry is not None and registry_entry.entity_name
        else _fallback_entity_name(hass, definition.backing_entity_id)
    )
    if registry_entry is None or registry_entry.device_id is None:
        return entity_name

    device = dr.async_get(hass).async_get(registry_entry.device_id)
    if device is None:
        return entity_name
    device_name = device.name_by_user or device.name
    return f"{device_name} {entity_name}" if device_name else entity_name


def _fallback_entity_name(hass: HomeAssistant, entity_id: str) -> str:
    """Return a friendly state name or humanized entity object ID."""
    if (state := hass.states.get(entity_id)) is not None:
        friendly_name = state.attributes.get(ATTR_FRIENDLY_NAME)
        if isinstance(friendly_name, str) and friendly_name:
            return friendly_name
    object_id = entity_id.partition(".")[2]
    return object_id.replace("_", " ").title()
