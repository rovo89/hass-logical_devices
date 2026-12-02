"""Logical Devices integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .manager import LogicalDeviceManager

type LogicalDevicesConfigEntry = ConfigEntry[LogicalDeviceManager]

PLATFORMS: tuple[Platform, ...] = (
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.FAN,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SELECT,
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


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    entry: LogicalDevicesConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Delete an integration-owned logical device from Home Assistant's UI."""
    logical_device_id = next(
        (
            identifier
            for domain, identifier in device_entry.identifiers
            if domain == DOMAIN
        ),
        None,
    )
    if logical_device_id is None:
        return False
    try:
        entry.runtime_data.get(logical_device_id)
    except KeyError:
        return False
    await entry.runtime_data.async_delete(logical_device_id)
    return True
