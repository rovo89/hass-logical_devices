"""Logical Devices integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .manager import LogicalDeviceManager

type LogicalDevicesConfigEntry = ConfigEntry[LogicalDeviceManager]


async def async_setup_entry(
    hass: HomeAssistant, entry: LogicalDevicesConfigEntry
) -> bool:
    """Set up Logical Devices from a config entry."""
    manager = LogicalDeviceManager(hass, entry.entry_id)
    await manager.async_load()
    entry.runtime_data = manager
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: LogicalDevicesConfigEntry
) -> bool:
    """Unload Logical Devices."""
    return True
