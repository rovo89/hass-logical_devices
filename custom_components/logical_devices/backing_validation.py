"""Rules for the backing entities of proxies, shared by every management surface.

The options flow and the WebSocket API both create and rebind proxies through these
functions, so they accept and reject exactly the same backing entities.
"""

from typing import TYPE_CHECKING, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .manager import BackingRef, NewProxy
from .running_total import cumulative_unit, units_compatible

if TYPE_CHECKING:
    from .models import ProxyDefinition, ProxyPlatform

SUPPORTED_PROXY_DOMAINS: tuple[ProxyPlatform, ...] = (
    "binary_sensor",
    "button",
    "climate",
    "cover",
    "fan",
    "light",
    "number",
    "select",
    "sensor",
    "switch",
)

ERROR_INVALID_BACKING_ENTITY: Final = "invalid_backing_entity"
ERROR_INVALID_RUNNING_TOTAL_BACKING: Final = "invalid_running_total_backing"

_NEEDS_CUMULATIVE_SENSOR: Final = (
    "a running total needs a cumulative sensor (state class total or total "
    "increasing) with a unit"
)


class BackingValidationError(ValueError):
    """Raised when an entity cannot back the requested proxy.

    ``code`` is the stable error identifier shown by the flow and returned by the
    WebSocket API, which also returns the message.
    """

    code: str = ERROR_INVALID_BACKING_ENTITY

    def __init__(self, entity_id: str, reason: str) -> None:
        """Initialize the error with the rejected entity and the reason."""
        super().__init__(f"{entity_id}: {reason}")


class InvalidBackingEntityError(BackingValidationError):
    """The entity is unsupported, missing, another proxy, or of the wrong domain."""

    code = ERROR_INVALID_BACKING_ENTITY


class InvalidRunningTotalBackingError(BackingValidationError):
    """The entity is no cumulative sensor with a suitable unit for a running total."""

    code = ERROR_INVALID_RUNNING_TOTAL_BACKING


def proxy_platform(entity_id: str) -> ProxyPlatform | None:
    """Return the supported proxy platform for an entity ID."""
    domain = entity_id.partition(".")[0]
    for platform in SUPPORTED_PROXY_DOMAINS:
        if domain == platform:
            return platform
    return None


def validate_new_proxy(
    hass: HomeAssistant,
    entity_id: str,
    *,
    running_total: bool = False,
    bound: bool = True,
) -> NewProxy:
    """Validate a backing entity for a new proxy and return the proxy to create.

    The entity needs a supported domain, a registry entry or a state, and must not
    be a Logical Devices proxy. A running total needs a cumulative sensor.
    """
    platform = proxy_platform(entity_id)
    if platform is None:
        raise InvalidBackingEntityError(entity_id, "unsupported entity domain")
    backing = _existing_backing(hass, entity_id)
    running_total_unit = None
    if running_total:
        running_total_unit = (
            cumulative_unit(hass, entity_id) if platform == "sensor" else None
        )
        if running_total_unit is None:
            raise InvalidRunningTotalBackingError(entity_id, _NEEDS_CUMULATIVE_SENSOR)
    return NewProxy(
        platform=platform,
        backing=backing,
        running_total_unit=running_total_unit,
        bound=bound,
    )


def validate_rebind(
    hass: HomeAssistant, proxy: ProxyDefinition, entity_id: str
) -> BackingRef:
    """Validate a backing entity for connecting or rebinding an existing proxy.

    The entity must meet the rules for a new proxy and keep the proxy's platform. A
    running total can only continue from a cumulative sensor whose unit converts to
    the unit fixed at its creation.
    """
    if proxy_platform(entity_id) != proxy.platform:
        raise InvalidBackingEntityError(
            entity_id, f"the proxy needs a {proxy.platform} entity"
        )
    backing = _existing_backing(hass, entity_id)
    if proxy.running_total_unit is not None:
        backing_unit = cumulative_unit(hass, entity_id)
        if backing_unit is None or not units_compatible(
            backing_unit, proxy.running_total_unit
        ):
            raise InvalidRunningTotalBackingError(
                entity_id,
                f"{_NEEDS_CUMULATIVE_SENSOR} convertible to {proxy.running_total_unit}",
            )
    return backing


def is_valid_rebind(
    hass: HomeAssistant, proxy: ProxyDefinition, entity_id: str
) -> bool:
    """Return whether validate_rebind accepts the entity for the proxy."""
    try:
        validate_rebind(hass, proxy, entity_id)
    except BackingValidationError:
        return False
    return True


def _existing_backing(hass: HomeAssistant, entity_id: str) -> BackingRef:
    """Return the reference to an existing entity that is not one of our proxies."""
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None and hass.states.get(entity_id) is None:
        raise InvalidBackingEntityError(entity_id, "no such entity")
    if registry_entry is not None and registry_entry.platform == DOMAIN:
        raise InvalidBackingEntityError(entity_id, "a proxy cannot back another proxy")
    return BackingRef(
        entity_id, registry_entry.id if registry_entry is not None else None
    )
