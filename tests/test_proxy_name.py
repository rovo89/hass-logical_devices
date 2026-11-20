"""Tests for Home Assistant-native proxy entity naming."""

from dataclasses import dataclass
from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.models import ProxyDefinition
from custom_components.logical_devices.proxy_name import resolve_proxy_name

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FakeEntityEntry:
    """Backing entity metadata used to derive a proxy name."""

    entity_name: str
    device_id: str | None


@dataclass
class FakeDeviceEntry:
    """Backing device metadata used to derive a proxy name."""

    name: str | None
    name_by_user: str | None = None


class FakeEntityRegistry:
    """Resolve one backing entity by registry ID or entity ID."""

    def __init__(self, entry: FakeEntityEntry) -> None:
        """Store the backing entity entry."""
        self.entry = entry

    def async_get(self, key: str) -> FakeEntityEntry | None:
        """Resolve the configured backing entity."""
        if key in {"backing-registry-id", "switch.relay"}:
            return self.entry
        return None


class FakeDeviceRegistry:
    """Resolve one optional backing device."""

    def __init__(self, entry: FakeDeviceEntry | None) -> None:
        """Store the backing device entry."""
        self.entry = entry

    def async_get(self, device_id: str) -> FakeDeviceEntry | None:
        """Resolve the configured backing device."""
        return self.entry if device_id == "backing-device-id" else None


def _definition(*, registry_id: str | None = "backing-registry-id") -> ProxyDefinition:
    """Create a switch proxy definition for naming tests."""
    return ProxyDefinition(
        id="proxy-id",
        logical_device_id="logical-device-id",
        platform="switch",
        backing_entity_id="switch.relay",
        backing_entity_registry_id=registry_id,
    )


async def test_name_combines_backing_device_and_entity_names(tmp_path: Path) -> None:
    """A device-backed entity contributes both native names."""
    hass = HomeAssistant(str(tmp_path))
    entity_registry = FakeEntityRegistry(FakeEntityEntry("Relay", "backing-device-id"))
    device_registry = FakeDeviceRegistry(
        FakeDeviceEntry("Fallback device", name_by_user="Utility Shed")
    )

    with (
        patch.object(er, "async_get", return_value=entity_registry),
        patch.object(dr, "async_get", return_value=device_registry),
    ):
        assert resolve_proxy_name(hass, _definition()) == "Utility Shed Relay"


async def test_name_uses_entity_name_without_backing_device(tmp_path: Path) -> None:
    """A registry entity without a device contributes only its native name."""
    hass = HomeAssistant(str(tmp_path))
    entity_registry = FakeEntityRegistry(FakeEntityEntry("Tariff", None))

    with patch.object(er, "async_get", return_value=entity_registry):
        assert resolve_proxy_name(hass, _definition()) == "Tariff"


async def test_registryless_name_uses_friendly_state_name(tmp_path: Path) -> None:
    """A registry-less backing entity uses its state friendly name."""
    hass = HomeAssistant(str(tmp_path))
    hass.states.async_set("switch.relay", "off", {"friendly_name": "Garden Relay"})

    with patch.object(er, "async_get", side_effect=RuntimeError):
        assert resolve_proxy_name(hass, _definition(registry_id=None)) == "Garden Relay"


async def test_registryless_name_humanizes_entity_id(tmp_path: Path) -> None:
    """An entity ID supplies a stable fallback when no other name exists."""
    hass = HomeAssistant(str(tmp_path))

    with patch.object(er, "async_get", side_effect=RuntimeError):
        assert resolve_proxy_name(hass, _definition(registry_id=None)) == "Relay"
