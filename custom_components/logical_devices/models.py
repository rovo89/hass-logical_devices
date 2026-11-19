"""Persistent data models for Logical Devices."""

from dataclasses import dataclass
from typing import Any, Literal, Self

type ProxyPlatform = Literal["binary_sensor", "sensor", "switch"]
SUPPORTED_PROXY_PLATFORMS: frozenset[str] = frozenset(
    {"binary_sensor", "sensor", "switch"}
)


class InvalidStoredDataError(ValueError):
    """Raised when persisted integration data is malformed."""


@dataclass(frozen=True, slots=True)
class LogicalDevice:
    """A user-defined logical device."""

    id: str
    name: str
    area_id: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        """Return a JSON-serializable representation."""
        return {"id": self.id, "name": self.name, "area_id": self.area_id}

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build a logical device from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("logical device must be an object")
        raw: dict[Any, Any] = value
        device_id = raw.get("id")
        name = raw.get("name")
        area_id = raw.get("area_id")
        if not isinstance(device_id, str) or not device_id:
            raise InvalidStoredDataError("logical device id must be a non-empty string")
        if not isinstance(name, str) or not name:
            raise InvalidStoredDataError(
                "logical device name must be a non-empty string"
            )
        if area_id is not None and not isinstance(area_id, str):
            raise InvalidStoredDataError(
                "logical device area_id must be a string or null"
            )
        return cls(id=device_id, name=name, area_id=area_id)


@dataclass(frozen=True, slots=True)
class ProxyDefinition:
    """Persistent identity and backing reference for a proxy entity."""

    id: str
    logical_device_id: str
    name: str
    platform: ProxyPlatform
    backing_entity_id: str
    backing_entity_registry_id: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        """Return a JSON-serializable representation."""
        return {
            "id": self.id,
            "logical_device_id": self.logical_device_id,
            "name": self.name,
            "platform": self.platform,
            "backing_entity_id": self.backing_entity_id,
            "backing_entity_registry_id": self.backing_entity_registry_id,
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build a proxy definition from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("proxy definition must be an object")
        raw: dict[Any, Any] = value
        proxy_id = raw.get("id")
        logical_device_id = raw.get("logical_device_id")
        name = raw.get("name")
        platform = raw.get("platform")
        backing_entity_id = raw.get("backing_entity_id")
        backing_registry_id = raw.get("backing_entity_registry_id")
        if not isinstance(proxy_id, str) or not proxy_id:
            raise InvalidStoredDataError("proxy id must be a non-empty string")
        if not isinstance(logical_device_id, str) or not logical_device_id:
            raise InvalidStoredDataError(
                "proxy logical_device_id must be a non-empty string"
            )
        if not isinstance(name, str) or not name:
            raise InvalidStoredDataError("proxy name must be a non-empty string")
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
        return cls(
            id=proxy_id,
            logical_device_id=logical_device_id,
            name=name,
            platform=platform,
            backing_entity_id=backing_entity_id,
            backing_entity_registry_id=backing_registry_id,
        )


@dataclass(frozen=True, slots=True)
class IntegrationData:
    """All persisted integration data."""

    logical_devices: tuple[LogicalDevice, ...] = ()
    proxies: tuple[ProxyDefinition, ...] = ()

    def as_dict(self) -> dict[str, list[dict[str, str | None]]]:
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
