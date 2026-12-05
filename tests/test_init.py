"""Tests for config-entry setup and unload orchestration."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from custom_components.logical_devices import (
    PLATFORMS,
    LogicalDevicesConfigEntry,
    async_remove_config_entry_device,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.logical_devices.const import DOMAIN, SIGNAL_UPDATED

if TYPE_CHECKING:
    from pathlib import Path


class FakeEntry:
    """Minimal config entry with optional runtime data."""

    runtime_data: FakeManager

    def __init__(self) -> None:
        """Initialize the entry identity."""
        self.entry_id = "config-entry-id"


class FakeManager:
    """Record manager loading during config-entry setup."""

    def __init__(self, hass: HomeAssistant, config_entry_id: str) -> None:
        """Capture manager construction arguments."""
        self.hass = hass
        self.config_entry_id = config_entry_id
        self.loaded = False
        self.deleted: list[str] = []

    async def async_load(self) -> None:
        """Record loading."""
        self.loaded = True

    def get(self, logical_device_id: str) -> object:
        """Resolve the one configured logical device."""
        if logical_device_id != "logical-device-id":
            raise KeyError(logical_device_id)
        return object()

    async def async_delete(self, logical_device_id: str) -> None:
        """Record native device deletion."""
        self.deleted.append(logical_device_id)


@dataclass
class FakeDeviceEntry:
    """Minimal Home Assistant device-registry entry."""

    identifiers: set[tuple[str, str]]


class FakeConfigEntries:
    """Record forwarded setup and unload operations."""

    def __init__(
        self,
        *,
        unload_result: bool = True,
        setup_error: Exception | None = None,
    ) -> None:
        """Configure platform lifecycle behavior."""
        self.unload_result = unload_result
        self.setup_error = setup_error
        self.forwarded: list[tuple[object, tuple[Platform, ...]]] = []
        self.unloaded: list[tuple[object, tuple[Platform, ...]]] = []

    async def async_forward_entry_setups(
        self, entry: object, platforms: tuple[Platform, ...]
    ) -> None:
        """Record platform forwarding or raise the configured failure."""
        self.forwarded.append((entry, platforms))
        if self.setup_error is not None:
            raise self.setup_error

    async def async_unload_platforms(
        self, entry: object, platforms: tuple[Platform, ...]
    ) -> bool:
        """Record platform unloading and return the configured result."""
        self.unloaded.append((entry, platforms))
        return self.unload_result


def _hass(tmp_path: Path, config_entries: FakeConfigEntries) -> HomeAssistant:
    """Create a minimal Home Assistant instance with config-entry services."""
    hass = HomeAssistant(str(tmp_path))
    object.__setattr__(hass, "config_entries", config_entries)
    return hass


async def test_setup_loads_manager_and_forwards_all_platforms(tmp_path: Path) -> None:
    """Setup loads runtime data before forwarding every implemented platform."""
    config_entries = FakeConfigEntries()
    hass = _hass(tmp_path, config_entries)
    raw_entry = FakeEntry()
    entry = cast("LogicalDevicesConfigEntry", raw_entry)

    with (
        patch(
            "custom_components.logical_devices.LogicalDeviceManager",
            FakeManager,
        ),
        patch("custom_components.logical_devices.async_register_panel"),
    ):
        result = await async_setup_entry(hass, entry)

    assert result
    runtime_data = entry.runtime_data
    assert isinstance(runtime_data, FakeManager)
    assert runtime_data.hass is hass
    assert runtime_data.config_entry_id == "config-entry-id"
    assert runtime_data.loaded
    assert config_entries.forwarded == [(raw_entry, PLATFORMS)]


async def test_setup_registers_the_panel_and_announces_the_finished_setup(
    tmp_path: Path,
) -> None:
    """The panel exists once the platforms are set up, then subscribers hear it."""
    config_entries = FakeConfigEntries()
    hass = _hass(tmp_path, config_entries)
    entry = cast("LogicalDevicesConfigEntry", FakeEntry())
    events: list[str] = []

    @callback
    def record_signal() -> None:
        events.append("signal")

    async_dispatcher_connect(hass, SIGNAL_UPDATED, record_signal)
    register_panel = AsyncMock(
        side_effect=lambda _hass: events.append(
            f"panel after {len(config_entries.forwarded)} forward"
        )
    )

    with (
        patch(
            "custom_components.logical_devices.LogicalDeviceManager",
            FakeManager,
        ),
        patch("custom_components.logical_devices.async_register_panel", register_panel),
    ):
        await async_setup_entry(hass, entry)

    register_panel.assert_awaited_once_with(hass)
    assert events == ["panel after 1 forward", "signal"]


async def test_setup_failure_clears_partial_runtime_data(tmp_path: Path) -> None:
    """A platform setup failure does not leave a partial runtime manager attached."""
    config_entries = FakeConfigEntries(setup_error=RuntimeError("setup failed"))
    hass = _hass(tmp_path, config_entries)
    raw_entry = FakeEntry()
    entry = cast("LogicalDevicesConfigEntry", raw_entry)

    register_panel = AsyncMock()
    with (
        patch(
            "custom_components.logical_devices.LogicalDeviceManager",
            FakeManager,
        ),
        patch("custom_components.logical_devices.async_register_panel", register_panel),
        pytest.raises(RuntimeError, match="setup failed"),
    ):
        await async_setup_entry(hass, entry)

    assert not hasattr(raw_entry, "runtime_data")
    register_panel.assert_not_awaited()


async def test_native_device_removal_deletes_logical_device(tmp_path: Path) -> None:
    """The native overflow action delegates cascading logical-device cleanup."""
    hass = _hass(tmp_path, FakeConfigEntries())
    raw_entry = FakeEntry()
    manager = FakeManager(hass, raw_entry.entry_id)
    raw_entry.runtime_data = manager

    removed = await async_remove_config_entry_device(
        hass,
        cast("LogicalDevicesConfigEntry", raw_entry),
        cast(
            "dr.DeviceEntry",
            FakeDeviceEntry({(DOMAIN, "logical-device-id")}),
        ),
    )

    assert removed
    assert manager.deleted == ["logical-device-id"]


async def test_native_device_removal_rejects_unowned_device(tmp_path: Path) -> None:
    """The native hook cannot delete a device not owned by this integration."""
    hass = _hass(tmp_path, FakeConfigEntries())
    raw_entry = FakeEntry()
    manager = FakeManager(hass, raw_entry.entry_id)
    raw_entry.runtime_data = manager

    removed = await async_remove_config_entry_device(
        hass,
        cast("LogicalDevicesConfigEntry", raw_entry),
        cast("dr.DeviceEntry", FakeDeviceEntry({("other", "logical-device-id")})),
    )

    assert not removed
    assert manager.deleted == []


@pytest.mark.parametrize("unload_result_value", [True, False])
async def test_unload_returns_platform_unload_result(
    tmp_path: Path,
    unload_result_value: object,
) -> None:
    """Unload delegates all platforms and preserves Home Assistant's result."""
    assert isinstance(unload_result_value, bool)
    unload_result = unload_result_value
    config_entries = FakeConfigEntries(unload_result=unload_result)
    hass = _hass(tmp_path, config_entries)
    raw_entry = FakeEntry()
    entry = cast("LogicalDevicesConfigEntry", raw_entry)
    schedule_panel_removal = Mock()

    with patch(
        "custom_components.logical_devices.async_schedule_panel_removal",
        schedule_panel_removal,
    ):
        result = await async_unload_entry(hass, entry)

    assert result is unload_result
    assert config_entries.unloaded == [(raw_entry, PLATFORMS)]
    # A panel stays while the platforms could not be unloaded.
    assert schedule_panel_removal.call_count == int(unload_result)
