"""Persistent data models for Logical Devices."""

from dataclasses import dataclass
from typing import Any, Literal, Self

type ProxyPlatform = Literal[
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
]
SUPPORTED_PROXY_PLATFORMS: frozenset[str] = frozenset(
    {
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
    }
)


type StoredValue = str | int | bool | None


class InvalidStoredDataError(ValueError):
    """Raised when persisted integration data is malformed."""


@dataclass(frozen=True, slots=True)
class LogicalDevice:
    """A user-defined logical device."""

    id: str

    def as_dict(self) -> dict[str, StoredValue]:
        """Return a JSON-serializable representation."""
        return {"id": self.id}

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build a logical device from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("logical device must be an object")
        raw: dict[Any, Any] = value
        device_id = raw.get("id")
        if not isinstance(device_id, str) or not device_id:
            raise InvalidStoredDataError("logical device id must be a non-empty string")
        return cls(id=device_id)


@dataclass(frozen=True, slots=True)
class ProxyDefinition:
    """Persistent identity and backing reference for a proxy entity.

    An unbound proxy keeps its last backing reference for its initial name only;
    it neither resolves nor subscribes to it. ``binding_generation`` increases
    whenever the backing reference is set or cleared. A running-total sensor
    proxy accumulates its backing counter in ``running_total_unit`` instead of
    mirroring it.
    """

    id: str
    logical_device_id: str
    platform: ProxyPlatform
    backing_entity_id: str
    backing_entity_registry_id: str | None = None
    bound: bool = True
    binding_generation: int = 0
    running_total: bool = False
    running_total_unit: str | None = None

    def as_dict(self) -> dict[str, StoredValue]:
        """Return a JSON-serializable representation."""
        return {
            "id": self.id,
            "logical_device_id": self.logical_device_id,
            "platform": self.platform,
            "backing_entity_id": self.backing_entity_id,
            "backing_entity_registry_id": self.backing_entity_registry_id,
            "bound": self.bound,
            "binding_generation": self.binding_generation,
            "running_total": self.running_total,
            "running_total_unit": self.running_total_unit,
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build a proxy definition from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("proxy definition must be an object")
        raw: dict[Any, Any] = value
        proxy_id = raw.get("id")
        logical_device_id = raw.get("logical_device_id")
        platform = raw.get("platform")
        backing_entity_id = raw.get("backing_entity_id")
        backing_registry_id = raw.get("backing_entity_registry_id")
        if not isinstance(proxy_id, str) or not proxy_id:
            raise InvalidStoredDataError("proxy id must be a non-empty string")
        if not isinstance(logical_device_id, str) or not logical_device_id:
            raise InvalidStoredDataError(
                "proxy logical_device_id must be a non-empty string"
            )
        if platform not in SUPPORTED_PROXY_PLATFORMS:
            raise InvalidStoredDataError("proxy platform is not supported")
        if not isinstance(backing_entity_id, str) or "." not in backing_entity_id:
            raise InvalidStoredDataError("proxy backing_entity_id is invalid")
        if backing_entity_id.partition(".")[0] != platform:
            raise InvalidStoredDataError(
                "proxy platform must match its backing entity domain"
            )
        if backing_registry_id is not None and not isinstance(backing_registry_id, str):
            raise InvalidStoredDataError(
                "proxy backing_entity_registry_id must be a string or null"
            )
        bound, binding_generation = _parse_binding(raw)
        running_total, running_total_unit = _parse_running_total(raw, platform)
        return cls(
            id=proxy_id,
            logical_device_id=logical_device_id,
            platform=platform,
            backing_entity_id=backing_entity_id,
            backing_entity_registry_id=backing_registry_id,
            bound=bound,
            binding_generation=binding_generation,
            running_total=running_total,
            running_total_unit=running_total_unit,
        )


def _parse_binding(raw: dict[Any, Any]) -> tuple[bool, int]:
    """Parse binding state; older definitions are bound, first generation."""
    bound = raw.get("bound", True)
    binding_generation = raw.get("binding_generation", 0)
    if not isinstance(bound, bool):
        raise InvalidStoredDataError("proxy bound must be a boolean")
    if (
        isinstance(binding_generation, bool)
        or not isinstance(binding_generation, int)
        or binding_generation < 0
    ):
        raise InvalidStoredDataError(
            "proxy binding_generation must be a non-negative integer"
        )
    return bound, binding_generation


def _parse_running_total(raw: dict[Any, Any], platform: str) -> tuple[bool, str | None]:
    """Parse the running-total mode; older definitions mirror their backing."""
    running_total = raw.get("running_total", False)
    unit = raw.get("running_total_unit")
    if not isinstance(running_total, bool):
        raise InvalidStoredDataError("proxy running_total must be a boolean")
    if not running_total:
        if unit is not None:
            raise InvalidStoredDataError(
                "proxy running_total_unit requires running_total"
            )
        return False, None
    if platform != "sensor":
        raise InvalidStoredDataError("only sensor proxies can keep a running total")
    if not isinstance(unit, str) or not unit:
        raise InvalidStoredDataError(
            "proxy running_total_unit must be a non-empty string"
        )
    return True, unit


@dataclass(frozen=True, slots=True)
class IntegrationData:
    """All persisted integration data."""

    logical_devices: tuple[LogicalDevice, ...] = ()
    proxies: tuple[ProxyDefinition, ...] = ()

    def as_dict(self) -> dict[str, list[dict[str, StoredValue]]]:
        """Return a JSON-serializable representation."""
        return {
            "logical_devices": [device.as_dict() for device in self.logical_devices],
            "proxies": [proxy.as_dict() for proxy in self.proxies],
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build integration data from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("integration data must be an object")
        raw_devices = value.get("logical_devices", [])
        raw_proxies = value.get("proxies", [])
        if not isinstance(raw_devices, list):
            raise InvalidStoredDataError("logical_devices must be a list")
        if not isinstance(raw_proxies, list):
            raise InvalidStoredDataError("proxies must be a list")
        devices = tuple(LogicalDevice.from_dict(item) for item in raw_devices)
        proxies = tuple(ProxyDefinition.from_dict(item) for item in raw_proxies)
        if len({device.id for device in devices}) != len(devices):
            raise InvalidStoredDataError("logical device ids must be unique")
        if len({proxy.id for proxy in proxies}) != len(proxies):
            raise InvalidStoredDataError("proxy ids must be unique")
        device_ids = {device.id for device in devices}
        if any(proxy.logical_device_id not in device_ids for proxy in proxies):
            raise InvalidStoredDataError("proxy references an unknown logical device")
        return cls(logical_devices=devices, proxies=proxies)
