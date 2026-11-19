"""Logical device lifecycle manager."""

from dataclasses import replace
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MANUFACTURER, MODEL
from .models import IntegrationData, LogicalDevice

STORAGE_VERSION = 1


class LogicalDeviceManager:
    """Own persistent definitions and Home Assistant device entries."""

    def __init__(self, hass: HomeAssistant, config_entry_id: str) -> None:
        """Initialize the manager."""
        self._hass = hass
        self._config_entry_id = config_entry_id
        self._store = Store[dict[str, Any]](
            hass,
            STORAGE_VERSION,
            f"{DOMAIN}.{config_entry_id}",
        )
        self._data = IntegrationData()

    @property
    def logical_devices(self) -> tuple[LogicalDevice, ...]:
        """Return logical devices in stable storage order."""
        return self._data.logical_devices

    async def async_load(self) -> None:
        """Load definitions and reconcile their device registry entries."""
        stored = await self._store.async_load()
        self._data = IntegrationData.from_dict(stored or {})
        for logical_device in self._data.logical_devices:
            self._register_device(logical_device)

    async def async_create(
        self, name: str, area_id: str | None = None
    ) -> LogicalDevice:
        """Create and register a logical device."""
        logical_device = LogicalDevice(id=uuid4().hex, name=name, area_id=area_id)
        self._data = replace(
            self._data,
            logical_devices=(*self._data.logical_devices, logical_device),
        )
        await self._async_save()
        self._register_device(logical_device)
        return logical_device

    async def async_update(
        self,
        logical_device_id: str,
        *,
        name: str,
        area_id: str | None,
    ) -> LogicalDevice:
        """Update a logical device without changing its identity."""
        current = self.get(logical_device_id)
        updated = replace(current, name=name, area_id=area_id)
        self._data = replace(
            self._data,
            logical_devices=tuple(
                updated if item.id == logical_device_id else item
                for item in self._data.logical_devices
            ),
        )
        await self._async_save()
        self._register_device(updated)
        return updated

    async def async_delete(self, logical_device_id: str) -> None:
        """Delete a logical device definition and registry entry."""
        self.get(logical_device_id)
        self._data = replace(
            self._data,
            logical_devices=tuple(
                item
                for item in self._data.logical_devices
                if item.id != logical_device_id
            ),
        )
        await self._async_save()

        registry = dr.async_get(self._hass)
        if entry := registry.async_get_device(
            identifiers={(DOMAIN, logical_device_id)}
        ):
            registry.async_remove_device(entry.id)

    def get(self, logical_device_id: str) -> LogicalDevice:
        """Return a logical device or raise KeyError."""
        for logical_device in self._data.logical_devices:
            if logical_device.id == logical_device_id:
                return logical_device
        raise KeyError(logical_device_id)

    async def _async_save(self) -> None:
        """Persist all definitions atomically."""
        await self._store.async_save(self._data.as_dict())

    def _register_device(self, logical_device: LogicalDevice) -> dr.DeviceEntry:
        """Create or reconcile a Home Assistant device registry entry."""
        registry = dr.async_get(self._hass)
        entry = registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, logical_device.id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=logical_device.name,
        )
        updated_entry = registry.async_update_device(
            entry.id,
            area_id=logical_device.area_id,
        )
        if updated_entry is None:
            raise RuntimeError("device registry entry disappeared during update")
        return updated_entry
