"""Diagnostics support for Logical Devices."""

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .manager import STORAGE_VERSION

if TYPE_CHECKING:
    from . import LogicalDevicesConfigEntry
    from .models import ProxyDefinition


class _DiagnosticAliases:
    """Assign report-scoped aliases to sensitive identifiers."""

    def __init__(self) -> None:
        self._aliases: dict[str, str] = {}

    def alias(self, value: str) -> str:
        """Return the same non-identifying alias for each repeated value."""
        if value not in self._aliases:
            self._aliases[value] = f"item{len(self._aliases) + 1:02d}"
        return self._aliases[value]


@dataclass(frozen=True, slots=True)
class _DiagnosticsContext:
    """Shared state used while building one diagnostics report."""

    logical_device_ids: set[str]
    aliases: _DiagnosticAliases
    shared_running_total_backings: frozenset[str] = frozenset()


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
) -> dict[str, Any]:
    """Return privacy-preserving structural diagnostics for a config entry."""
    manager = entry.runtime_data
    logical_device_ids = {device.id for device in manager.logical_devices}
    entity_registry = er.async_get(hass)
    platform_counts = Counter(proxy.platform for proxy in manager.proxies)
    # Two running totals on one backing counter would both count its growth.
    running_total_backings = Counter(
        resolved
        for proxy in manager.proxies
        if proxy.running_total
        and (resolved := _resolve_backing(entity_registry, proxy)[1]) is not None
    )
    context = _DiagnosticsContext(
        logical_device_ids,
        _DiagnosticAliases(),
        frozenset(
            backing for backing, count in running_total_backings.items() if count > 1
        ),
    )

    return {
        "config_entry_version": entry.version,
        "storage_version": STORAGE_VERSION,
        "logical_device_count": len(manager.logical_devices),
        "proxy_count": len(manager.proxies),
        "proxy_platform_counts": {
            "binary_sensor": platform_counts["binary_sensor"],
            "button": platform_counts["button"],
            "climate": platform_counts["climate"],
            "cover": platform_counts["cover"],
            "fan": platform_counts["fan"],
            "light": platform_counts["light"],
            "number": platform_counts["number"],
            "select": platform_counts["select"],
            "sensor": platform_counts["sensor"],
            "switch": platform_counts["switch"],
        },
        "proxies": [
            _proxy_diagnostics(
                hass,
                entity_registry,
                proxy,
                context,
                index=index,
            )
            for index, proxy in enumerate(manager.proxies)
        ],
    }


def _proxy_diagnostics(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    proxy: ProxyDefinition,
    context: _DiagnosticsContext,
    *,
    index: int,
) -> dict[str, Any]:
    """Return redacted structural health for one proxy definition."""
    proxy_entity_id = entity_registry.async_get_entity_id(
        proxy.platform,
        DOMAIN,
        proxy.id,
    )
    backing_registry_entry, resolved_backing_entity_id = _resolve_backing(
        entity_registry, proxy
    )
    backing_state = (
        hass.states.get(resolved_backing_entity_id)
        if resolved_backing_entity_id is not None
        else None
    )
    warnings: list[str] = []
    aliases = context.aliases

    if proxy.logical_device_id not in context.logical_device_ids:
        warnings.append("missing_logical_device")
    if proxy_entity_id is None:
        warnings.append("missing_proxy_registry_entry")
    # An unbound proxy deliberately has no backing entity; its stored reference
    # only names it, so a missing or unavailable source is not a fault.
    if proxy.bound:
        if (
            proxy.backing_entity_registry_id is not None
            and backing_registry_entry is None
        ):
            warnings.append("missing_backing_registry_entry")
        if resolved_backing_entity_id is None or backing_state is None:
            warnings.append("missing_backing_entity")
        elif backing_state.state == STATE_UNAVAILABLE:
            warnings.append("backing_unavailable")
        if (
            proxy.running_total
            and resolved_backing_entity_id in context.shared_running_total_backings
        ):
            warnings.append("shared_running_total_backing")
    if (resolved_backing_entity_id or proxy.backing_entity_id).partition(".")[
        0
    ] != proxy.platform:
        warnings.append("backing_domain_mismatch")

    return {
        "index": index,
        "proxy_id": aliases.alias(proxy.id),
        "platform": proxy.platform,
        "logical_device_id": aliases.alias(proxy.logical_device_id),
        "logical_device_exists": proxy.logical_device_id in context.logical_device_ids,
        "proxy_registry_entry_exists": proxy_entity_id is not None,
        "bound": proxy.bound,
        "running_total": proxy.running_total,
        "proxy_entity_id": (
            aliases.alias(proxy_entity_id) if proxy_entity_id is not None else None
        ),
        "backing_registry_id_stored": proxy.backing_entity_registry_id is not None,
        "backing_registry_entry_exists": (
            backing_registry_entry is not None
            if proxy.bound and proxy.backing_entity_registry_id is not None
            else None
        ),
        "resolved_backing_entity_id": (
            aliases.alias(resolved_backing_entity_id)
            if resolved_backing_entity_id is not None
            else None
        ),
        "backing_entity_exists": backing_state is not None,
        "backing_available": (
            backing_state is not None and backing_state.state != STATE_UNAVAILABLE
        ),
        "backing_domain_matches": (
            (resolved_backing_entity_id or proxy.backing_entity_id).partition(".")[0]
            == proxy.platform
        ),
        "warnings": warnings,
    }


def _resolve_backing(
    entity_registry: er.EntityRegistry,
    proxy: ProxyDefinition,
) -> tuple[er.RegistryEntry | None, str | None]:
    """Return the backing registry entry and entity ID a bound proxy resolves to."""
    if not proxy.bound:
        return None, None
    if proxy.backing_entity_registry_id is None:
        return None, proxy.backing_entity_id
    entry = entity_registry.async_get(proxy.backing_entity_registry_id)
    return entry, entry.entity_id if entry is not None else None
