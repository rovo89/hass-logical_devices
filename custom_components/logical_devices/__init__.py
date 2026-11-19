"""Logical Devices integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .manager import LogicalDeviceManager

type LogicalDevicesConfigEntry = ConfigEntry[LogicalDeviceManager]

PLATFORMS: tuple[Platform, ...] = (
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.SWITCH,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: LogicalDevicesConfigEntry
) -> bool:
    """Set up Logical Devices from a config entry."""
    manager = LogicalDeviceManager(hass, entry.entry_id)
    await manager.async_load()
    entry.runtime_data = manager
    setup_complete = False
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        setup_complete = True
    finally:
        if not setup_complete:
            object.__delattr__(entry, "runtime_data")
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: LogicalDevicesConfigEntry
) -> bool:
    """Unload Logical Devices."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
