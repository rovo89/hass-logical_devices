"""Tests for Logical Devices management flows."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.config_flow import LogicalDevicesOptionsFlow
from custom_components.logical_devices.const import (
    ACTION_CREATE,
    ACTION_CREATE_PROXY,
    ACTION_DELETE_PROXY,
    ACTION_REBIND_PROXY,
    ACTION_RENAME_PROXY,
    CONF_ACTION,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_NAME,
    CONF_PROXY_ID,
    DOMAIN,
)
from custom_components.logical_devices.models import LogicalDevice, ProxyDefinition

if TYPE_CHECKING:
    from pathlib import Path

    from custom_components.logical_devices.models import ProxyPlatform


@dataclass
class FakeRegistryEntry:
    """Minimal entity-registry entry for proxy creation tests."""

    id: str
    platform: str


class FakeEntityRegistry:
    """Resolve one optional entity-registry entry."""

    def __init__(self, entry: FakeRegistryEntry | None) -> None:
        """Initialize the fake registry."""
        self.entry = entry

    def async_get(self, _entity_id: str) -> FakeRegistryEntry | None:
        """Return the configured registry entry."""
        return self.entry


class FakeManager:
    """Capture options-flow proxy creation calls."""

    def __init__(self) -> None:
        """Initialize a manager containing one logical device."""
        self.logical_devices: tuple[LogicalDevice, ...] = (LogicalDevice("device-id"),)
        self.device_names: dict[str, str] = {"device-id": "Pump"}
        self.proxies: tuple[ProxyDefinition, ...] = (
            ProxyDefinition(
                id="proxy-id",
                logical_device_id="device-id",
                name="Temperature",
                platform="sensor",
                backing_entity_id="sensor.source",
                backing_entity_registry_id="registry-id",
            ),
        )
        self.created: list[dict[str, Any]] = []
        self.logical_device_creations = 0
        self.deleted: list[str] = []
        self.rebound: list[dict[str, Any]] = []
        self.renamed: list[tuple[str, str]] = []

    def get(self, logical_device_id: str) -> LogicalDevice:
        """Return the configured logical device."""
        for logical_device in self.logical_devices:
            if logical_device_id == logical_device.id:
                return logical_device
        raise KeyError(logical_device_id)

    def get_name(self, logical_device_id: str) -> str:
        """Return the configured device-registry display name."""
        return self.device_names[logical_device_id]

    async def async_create(self) -> None:
        """Record generic logical-device creation."""
        self.logical_device_creations += 1

    async def async_create_proxy(
        self,
        logical_device_id: str,
        *,
        name: str,
        platform: ProxyPlatform,
        backing_entity_id: str,
        backing_entity_registry_id: str | None,
    ) -> None:
        """Record a proxy creation request."""
        self.created.append(
            {
                "logical_device_id": logical_device_id,
                "name": name,
                "platform": platform,
                "backing_entity_id": backing_entity_id,
                "backing_entity_registry_id": backing_entity_registry_id,
            }
        )

    async def async_rename_proxy(self, proxy_id: str, *, name: str) -> None:
        """Record a proxy rename request."""
        self.renamed.append((proxy_id, name))

    def get_proxy(self, proxy_id: str) -> ProxyDefinition:
        """Return the configured proxy."""
        for proxy in self.proxies:
            if proxy_id == proxy.id:
                return proxy
        raise KeyError(proxy_id)

    async def async_rebind_proxy(
        self,
        proxy_id: str,
        *,
        backing_entity_id: str,
        backing_entity_registry_id: str | None,
    ) -> None:
        """Record a proxy source-rebinding request."""
        self.rebound.append(
            {
                "proxy_id": proxy_id,
                "backing_entity_id": backing_entity_id,
                "backing_entity_registry_id": backing_entity_registry_id,
            }
        )

    async def async_delete_proxy(self, proxy_id: str) -> None:
        """Record a proxy deletion request."""
        self.deleted.append(proxy_id)


@dataclass
class FakeConfigEntry:
    """Minimal config entry exposed to an options flow."""

    runtime_data: FakeManager
    entry_id: str = "config-entry-id"
    domain: str = DOMAIN


class FakeConfigEntries:
    """Expose the config entry and capture reload scheduling."""

    def __init__(self, entry: FakeConfigEntry) -> None:
        """Initialize config-entry access."""
        self.entry = entry
        self.reloads: list[str] = []

    def async_get_known_entry(self, _entry_id: str) -> FakeConfigEntry:
        """Return the options flow's config entry."""
        return self.entry

    def async_schedule_reload(self, entry_id: str) -> None:
        """Record a scheduled config-entry reload."""
        self.reloads.append(entry_id)


def _flow(
    tmp_path: Path,
) -> tuple[
    HomeAssistant,
    LogicalDevicesOptionsFlow,
    FakeManager,
    FakeConfigEntries,
]:
    """Create an options flow backed by minimal Home Assistant state."""
    hass = HomeAssistant(str(tmp_path))
    manager = FakeManager()
    config_entries = FakeConfigEntries(FakeConfigEntry(manager))
    object.__setattr__(hass, "config_entries", config_entries)
    flow = LogicalDevicesOptionsFlow()
    flow.hass = hass
    flow.handler = "config-entry-id"
    return hass, flow, manager, config_entries


async def test_create_proxy_action_routes_to_native_form(tmp_path: Path) -> None:
    """The management menu exposes proxy creation when a device exists."""
    _, flow, _, _ = _flow(tmp_path)

    result = await flow.async_step_init({CONF_ACTION: ACTION_CREATE_PROXY})
    result_data = cast("dict[str, Any]", result)

    assert result_data["type"] == "form"
    assert result_data["step_id"] == "create_proxy"
    schema = result_data["data_schema"]
    assert schema(
        {
            CONF_DEVICE_ID: "device-id",
            CONF_NAME: "Temperature",
            CONF_BACKING_ENTITY_ID: "sensor.source",
        }
    ) == {
        CONF_DEVICE_ID: "device-id",
        CONF_NAME: "Temperature",
        CONF_BACKING_ENTITY_ID: "sensor.source",
    }


async def test_create_logical_device_uses_native_defaults(tmp_path: Path) -> None:
    """Logical-device creation completes without a metadata prompt."""
    _, flow, manager, _ = _flow(tmp_path)

    result = cast(
        "dict[str, Any]",
        await flow.async_step_init({CONF_ACTION: ACTION_CREATE}),
    )

    assert result["type"] == "create_entry"
    assert manager.logical_device_creations == 1


async def test_management_menu_omits_native_device_edits(tmp_path: Path) -> None:
    """Name and area edits are delegated to Home Assistant's device screen."""
    _, flow, _, _ = _flow(tmp_path)

    result = cast("dict[str, Any]", await flow.async_step_init())
    schema = result["data_schema"]
    action_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_ACTION
    )

    assert {option["value"] for option in action_selector.config["options"]} == {
        "create",
        "create_proxy",
        "delete",
        "rename_proxy",
        "rebind_proxy",
        "delete_proxy",
    }


async def test_create_proxy_sorts_logical_device_selector(tmp_path: Path) -> None:
    """The logical-device dropdown starts with the first sorted device."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = (
        LogicalDevice("device-z"),
        LogicalDevice("device-a"),
    )
    manager.device_names = {"device-z": "Zebra", "device-a": "Alpaca"}

    result = cast("dict[str, Any]", await flow.async_step_create_proxy())
    schema = result["data_schema"]
    device_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_DEVICE_ID
    )

    assert device_selector.config["options"] == [
        {"value": "device-a", "label": "Alpaca"},
        {"value": "device-z", "label": "Zebra"},
    ]
    assert device_selector.config["sort"] is False


async def test_create_proxy_persists_registry_identity_and_reloads(
    tmp_path: Path,
) -> None:
    """A valid source is persisted with registry identity and appears at runtime."""
    _, flow, manager, config_entries = _flow(tmp_path)
    registry = FakeEntityRegistry(FakeRegistryEntry("registry-id", "mqtt"))

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_create_proxy(
            {
                CONF_DEVICE_ID: "device-id",
                CONF_NAME: "Temperature",
                CONF_BACKING_ENTITY_ID: "sensor.source",
            }
        )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.created == [
        {
            "logical_device_id": "device-id",
            "name": "Temperature",
            "platform": "sensor",
            "backing_entity_id": "sensor.source",
            "backing_entity_registry_id": "registry-id",
        }
    ]
    assert config_entries.reloads == ["config-entry-id"]


async def test_rename_proxy_preserves_selection_and_reloads(tmp_path: Path) -> None:
    """The rename form selects an existing proxy and schedules reconciliation."""
    _, flow, manager, config_entries = _flow(tmp_path)

    form = await flow.async_step_init({CONF_ACTION: ACTION_RENAME_PROXY})
    form_data = cast("dict[str, Any]", form)
    assert form_data["type"] == "form"
    assert form_data["step_id"] == "rename_proxy"
    assert form_data["data_schema"](
        {CONF_PROXY_ID: "proxy-id", CONF_NAME: "Room temperature"}
    ) == {CONF_PROXY_ID: "proxy-id", CONF_NAME: "Room temperature"}

    result = await flow.async_step_rename_proxy(
        {CONF_PROXY_ID: "proxy-id", CONF_NAME: "Room temperature"}
    )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.renamed == [("proxy-id", "Room temperature")]
    assert config_entries.reloads == ["config-entry-id"]


async def test_rebind_proxy_uses_two_steps_and_persists_registry_identity(
    tmp_path: Path,
) -> None:
    """Rebinding selects a proxy before accepting a same-platform source."""
    _, flow, manager, config_entries = _flow(tmp_path)

    select_proxy = await flow.async_step_init({CONF_ACTION: ACTION_REBIND_PROXY})
    select_proxy_data = cast("dict[str, Any]", select_proxy)
    assert select_proxy_data["type"] == "form"
    assert select_proxy_data["step_id"] == "rebind_proxy"

    select_source = await flow.async_step_rebind_proxy({CONF_PROXY_ID: "proxy-id"})
    select_source_data = cast("dict[str, Any]", select_source)
    assert select_source_data["type"] == "form"
    assert select_source_data["step_id"] == "rebind_proxy_source"
    assert select_source_data["data_schema"](
        {CONF_BACKING_ENTITY_ID: "sensor.new_source"}
    ) == {CONF_BACKING_ENTITY_ID: "sensor.new_source"}

    registry = FakeEntityRegistry(FakeRegistryEntry("new-registry-id", "mqtt"))
    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_rebind_proxy_source(
            {CONF_BACKING_ENTITY_ID: "sensor.new_source"}
        )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.rebound == [
        {
            "proxy_id": "proxy-id",
            "backing_entity_id": "sensor.new_source",
            "backing_entity_registry_id": "new-registry-id",
        }
    ]
    assert config_entries.reloads == ["config-entry-id"]


async def test_rebind_proxy_sorts_by_device_then_entity(tmp_path: Path) -> None:
    """The proxy dropdown groups devices and sorts entities within each group."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = (
        LogicalDevice("water"),
        LogicalDevice("battery"),
    )
    manager.device_names = {"water": "Water Pump", "battery": "Battery Bank"}
    manager.proxies = (
        ProxyDefinition(
            "water-voltage",
            "water",
            "Voltage",
            "sensor",
            "sensor.water_voltage",
        ),
        ProxyDefinition(
            "battery-temperature",
            "battery",
            "Temperature",
            "sensor",
            "sensor.battery_temperature",
        ),
        ProxyDefinition(
            "water-current",
            "water",
            "Current",
            "sensor",
            "sensor.water_current",
        ),
        ProxyDefinition(
            "battery-charge",
            "battery",
            "Charge",
            "sensor",
            "sensor.battery_charge",
        ),
    )

    result = cast("dict[str, Any]", await flow.async_step_rebind_proxy())
    schema = result["data_schema"]
    proxy_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_PROXY_ID
    )

    assert proxy_selector.config["options"] == [
        {"value": "battery-charge", "label": "Battery Bank / Charge"},
        {
            "value": "battery-temperature",
            "label": "Battery Bank / Temperature",
        },
        {"value": "water-current", "label": "Water Pump / Current"},
        {"value": "water-voltage", "label": "Water Pump / Voltage"},
    ]


@pytest.mark.parametrize(
    ("backing_entity_id", "registry_entry"),
    [
        ("switch.wrong_domain", FakeRegistryEntry("registry-id", "mqtt")),
        ("sensor.proxy", FakeRegistryEntry("registry-id", DOMAIN)),
        ("sensor.missing", None),
    ],
)
async def test_rebind_proxy_rejects_invalid_sources(
    tmp_path: Path,
    backing_entity_id: str,
    registry_entry: FakeRegistryEntry | None,
) -> None:
    """Cross-domain, self-proxy, and missing rebind sources are rejected."""
    _, flow, manager, config_entries = _flow(tmp_path)
    await flow.async_step_rebind_proxy({CONF_PROXY_ID: "proxy-id"})
    registry = FakeEntityRegistry(registry_entry)

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_rebind_proxy_source(
            {CONF_BACKING_ENTITY_ID: backing_entity_id}
        )
    result_data = cast("dict[str, Any]", result)

    assert result_data["type"] == "form"
    assert result_data["errors"] == {"base": "invalid_backing_entity"}
    assert manager.rebound == []
    assert config_entries.reloads == []


async def test_delete_proxy_uses_confirmation_form(tmp_path: Path) -> None:
    """The delete action confirms and delegates full cleanup to the manager."""
    _, flow, manager, config_entries = _flow(tmp_path)

    form = await flow.async_step_init({CONF_ACTION: ACTION_DELETE_PROXY})
    form_data = cast("dict[str, Any]", form)
    assert form_data["type"] == "form"
    assert form_data["step_id"] == "delete_proxy"
    assert form_data["description_placeholders"] == {
        "warning": "This removes the proxy entity but not its backing entity."
    }
    assert form_data["data_schema"]({CONF_PROXY_ID: "proxy-id"}) == {
        CONF_PROXY_ID: "proxy-id"
    }

    result = await flow.async_step_delete_proxy({CONF_PROXY_ID: "proxy-id"})

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.deleted == ["proxy-id"]
    assert config_entries.reloads == []


@pytest.mark.parametrize(
    ("backing_entity_id", "registry_entry"),
    [
        ("light.unsupported", FakeRegistryEntry("registry-id", "hue")),
        ("sensor.proxy", FakeRegistryEntry("registry-id", DOMAIN)),
        ("sensor.missing", None),
    ],
)
async def test_create_proxy_rejects_invalid_backing_entities(
    tmp_path: Path,
    backing_entity_id: str,
    registry_entry: FakeRegistryEntry | None,
) -> None:
    """Unsupported, self-referential, and missing sources are rejected."""
    _, flow, manager, config_entries = _flow(tmp_path)
    registry = FakeEntityRegistry(registry_entry)

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_create_proxy(
            {
                CONF_DEVICE_ID: "device-id",
                CONF_NAME: "Invalid",
                CONF_BACKING_ENTITY_ID: backing_entity_id,
            }
        )
    result_data = cast("dict[str, Any]", result)

    assert result_data["type"] == "form"
    assert result_data["errors"] == {"base": "invalid_backing_entity"}
    assert manager.created == []
    assert config_entries.reloads == []
