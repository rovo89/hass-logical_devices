"""Persistent data models for Logical Devices."""

from dataclasses import dataclass
from typing import Any, Self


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
class IntegrationData:
    """All persisted integration data."""

    logical_devices: tuple[LogicalDevice, ...] = ()

    def as_dict(self) -> dict[str, list[dict[str, str | None]]]:
        """Return a JSON-serializable representation."""
        return {
            "logical_devices": [device.as_dict() for device in self.logical_devices]
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Build integration data from persisted data."""
        if not isinstance(value, dict):
            raise InvalidStoredDataError("integration data must be an object")
        raw_devices = value.get("logical_devices", [])
        if not isinstance(raw_devices, list):
            raise InvalidStoredDataError("logical_devices must be a list")
        devices = tuple(LogicalDevice.from_dict(item) for item in raw_devices)
        if len({device.id for device in devices}) != len(devices):
            raise InvalidStoredDataError("logical device ids must be unique")
        return cls(logical_devices=devices)
