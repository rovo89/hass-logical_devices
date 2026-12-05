"""Suggest backing entities of one backing device for a logical device's proxies.

Moving a logical device to another backing device, for example a smart plug that
changes its role, should not need one pick per proxy. A candidate is an enabled
entity of the backing device that is valid for the proxy. The suggestion is the
candidate that has the same role as the proxy's last backing entity.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from homeassistant.components.sensor import ATTR_STATE_CLASS
from homeassistant.const import ATTR_DEVICE_CLASS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .backing_entity import backing_registry_entry
from .backing_validation import is_valid_rebind

if TYPE_CHECKING:
    from collections.abc import Iterable

    from .models import ProxyDefinition

# Characters that separate the parts of a unique ID.
_ID_SEPARATORS: Final = "_-:./ "


@dataclass(frozen=True, slots=True)
class ProxyBindingPreview:
    """The candidates for one proxy and the suggested one, if there is one."""

    proxy_id: str
    candidates: tuple[str, ...]
    suggested: str | None


def preview_device_binding(
    hass: HomeAssistant,
    proxies: Iterable[ProxyDefinition],
    backing_device_id: str,
) -> tuple[ProxyBindingPreview, ...]:
    """Return candidates and a suggestion per proxy for one backing device."""
    registry = er.async_get(hass)
    entries = er.async_entries_for_device(registry, backing_device_id)
    return tuple(_preview_proxy(hass, registry, proxy, entries) for proxy in proxies)


def _preview_proxy(
    hass: HomeAssistant,
    registry: er.EntityRegistry,
    proxy: ProxyDefinition,
    entries: Iterable[er.RegistryEntry],
) -> ProxyBindingPreview:
    """Collect the valid candidates of a proxy and pick the one with its role."""
    candidates = sorted(
        (entry for entry in entries if is_valid_rebind(hass, proxy, entry.entity_id)),
        key=lambda entry: entry.entity_id,
    )
    suggested = _suggest(hass, registry, proxy, candidates)
    return ProxyBindingPreview(
        proxy_id=proxy.id,
        candidates=tuple(entry.entity_id for entry in candidates),
        suggested=suggested.entity_id if suggested is not None else None,
    )


def _suggest(
    hass: HomeAssistant,
    registry: er.EntityRegistry,
    proxy: ProxyDefinition,
    candidates: list[er.RegistryEntry],
) -> er.RegistryEntry | None:
    """Pick the candidate with the role of the proxy's last backing entity.

    In this order: the only candidate with the same role key, the only candidate,
    the only candidate with the same device class and state class.
    """
    last = backing_registry_entry(hass, proxy)
    if last is not None and (key := _role_key(registry, last)) is not None:
        same_role = [c for c in candidates if _role_key(registry, c) == key]
        if len(same_role) == 1:
            return same_role[0]
    if len(candidates) == 1:
        return candidates[0]
    last_entity_id = _last_entity_id(proxy, last)
    if last_entity_id is not None:
        classes = _classes(hass, last_entity_id, last)
        same_classes = [
            c for c in candidates if _classes(hass, c.entity_id, c) == classes
        ]
        if len(same_classes) == 1:
            return same_classes[0]
    return None


def _last_entity_id(
    proxy: ProxyDefinition, last: er.RegistryEntry | None
) -> str | None:
    """Return the entity ID of the last backing entity, if it is still known."""
    if last is not None:
        return last.entity_id
    if proxy.backing_entity_registry_id is None:
        return proxy.backing_entity_id
    return None


def _role_key(registry: er.EntityRegistry, entry: er.RegistryEntry) -> str | None:
    """Return what identifies an entity's role independent of its device.

    This is the translation key, else the entity's own name as set by its
    integration, else its unique ID without the prefix that all entities of its
    device share, for example the MAC address of a Tasmota device.
    """
    if entry.translation_key:
        return entry.translation_key
    if name := entry.original_name_unprefixed or entry.original_name:
        return name
    return _unique_id_role(registry, entry)


def _unique_id_role(registry: er.EntityRegistry, entry: er.RegistryEntry) -> str | None:
    """Return the part of the unique ID after the prefix shared within its device."""
    if entry.device_id is None:
        return None
    unique_ids = [
        sibling.unique_id
        for sibling in er.async_entries_for_device(
            registry, entry.device_id, include_disabled_entities=True
        )
    ]
    if len(unique_ids) < 2:  # noqa: PLR2004  # One entity shares its prefix with none.
        return None
    shared = _shared_prefix(unique_ids)
    # Cut back to a separator, so that a shared first letter of the next part is
    # not mistaken for part of the device's identifier.
    prefix_length = max(shared.rfind(separator) for separator in _ID_SEPARATORS) + 1
    return entry.unique_id[prefix_length:] or None


def _shared_prefix(values: list[str]) -> str:
    """Return the longest prefix that all values start with."""
    # The prefix of the smallest and the largest value is the prefix of them all.
    first, last = min(values), max(values)
    length = 0
    for left, right in zip(first, last, strict=False):
        if left != right:
            break
        length += 1
    return first[:length]


def _classes(
    hass: HomeAssistant, entity_id: str, entry: er.RegistryEntry | None
) -> tuple[str | None, str | None]:
    """Return an entity's device class and state class.

    The current state wins over the registry, which only knows what the entity
    reported at registration.
    """
    device_class: object = None
    state_class: object = None
    if entry is not None:
        device_class = entry.device_class or entry.original_device_class
        state_class = (entry.capabilities or {}).get(ATTR_STATE_CLASS)
    if (state := hass.states.get(entity_id)) is not None:
        device_class = state.attributes.get(ATTR_DEVICE_CLASS, device_class)
        state_class = state.attributes.get(ATTR_STATE_CLASS, state_class)
    return (
        device_class if isinstance(device_class, str) else None,
        state_class if isinstance(state_class, str) else None,
    )
