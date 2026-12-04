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
    ACTION_EDIT_DEVICE_DETAILS,
    ACTION_MODIFY,
    ACTION_MODIFY_PROXY,
    ACTION_REBIND_PROXY,
    CONF_ACTION,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_HARDWARE_VERSION,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_MODEL_ID,
    CONF_PROXY_ID,
    CONF_RUNNING_TOTAL,
    CONF_SERIAL_NUMBER,
    CONF_SOFTWARE_VERSION,
    DOMAIN,
)
from custom_components.logical_devices.manager import LogicalDeviceDetails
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
        self.device_area_names: dict[str, str | None] = {"device-id": None}
        self.proxies: tuple[ProxyDefinition, ...] = (
            ProxyDefinition(
                id="proxy-id",
                logical_device_id="device-id",
                platform="sensor",
                backing_entity_id="sensor.source",
                backing_entity_registry_id="registry-id",
            ),
        )
        self.proxy_names: dict[str, str] = {"proxy-id": "Temperature"}
        self.created: list[dict[str, Any]] = []
        self.logical_device_creations = 0
        self.deleted: list[str] = []
        self.rebound: list[dict[str, Any]] = []
        self.details = LogicalDeviceDetails(
            manufacturer="Acme",
            model="Controller",
            model_id="CTRL-1",
            hardware_version="2",
            software_version="3.1",
            serial_number="ABC123",
        )
        self.updated_details: list[LogicalDeviceDetails] = []

    def get(self, logical_device_id: str) -> LogicalDevice:
        """Return the configured logical device."""
        for logical_device in self.logical_devices:
            if logical_device_id == logical_device.id:
                return logical_device
        raise KeyError(logical_device_id)

    def get_name(self, logical_device_id: str) -> str:
        """Return the configured device-registry display name."""
        return self.device_names[logical_device_id]

    def get_area_name(self, logical_device_id: str) -> str | None:
        """Return the configured area-registry display name."""
        return self.device_area_names[logical_device_id]

    def get_details(self, logical_device_id: str) -> LogicalDeviceDetails:
        """Return registry-owned descriptive metadata."""
        self.get(logical_device_id)
        return self.details

    def update_details(
        self, logical_device_id: str, details: LogicalDeviceDetails
    ) -> None:
        """Record a registry metadata update."""
        self.get(logical_device_id)
        self.updated_details.append(details)

    async def async_create(self) -> None:
        """Record generic logical-device creation."""
        self.logical_device_creations += 1

    async def async_create_proxy(
        self,
        logical_device_id: str,
        *,
        platform: ProxyPlatform,
        backing_entity_id: str,
        backing_entity_registry_id: str | None,
        running_total_unit: str | None = None,
    ) -> None:
        """Record a proxy creation request."""
        created: dict[str, str | None] = {
            "logical_device_id": logical_device_id,
            "platform": platform,
            "backing_entity_id": backing_entity_id,
            "backing_entity_registry_id": backing_entity_registry_id,
        }
        if running_total_unit is not None:
            created["running_total_unit"] = running_total_unit
        self.created.append(created)

    def get_proxy(self, proxy_id: str) -> ProxyDefinition:
        """Return the configured proxy."""
        for proxy in self.proxies:
            if proxy_id == proxy.id:
                return proxy
        raise KeyError(proxy_id)

    def get_proxy_name(self, proxy_id: str) -> str:
        """Return the configured entity-registry display name."""
        return self.proxy_names[proxy_id]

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


async def _select_device(
    flow: LogicalDevicesOptionsFlow,
    logical_device_id: str = "device-id",
) -> dict[str, Any]:
    """Select a logical device and return its scoped action form."""
    await flow.async_step_init({CONF_ACTION: ACTION_MODIFY})
    return cast(
        "dict[str, Any]",
        await flow.async_step_select_device({CONF_DEVICE_ID: logical_device_id}),
    )


async def _select_proxy(
    flow: LogicalDevicesOptionsFlow,
    proxy_id: str = "proxy-id",
) -> dict[str, Any]:
    """Select a proxy and return its modification form."""
    await _select_device(flow)
    await flow.async_step_device({CONF_ACTION: ACTION_MODIFY_PROXY})
    return cast(
        "dict[str, Any]",
        await flow.async_step_select_proxy({CONF_PROXY_ID: proxy_id}),
    )


async def test_create_proxy_action_routes_to_native_form(tmp_path: Path) -> None:
    """The management menu exposes proxy creation when a device exists."""
    _, flow, _, _ = _flow(tmp_path)

    await _select_device(flow)
    result = await flow.async_step_device({CONF_ACTION: ACTION_CREATE_PROXY})
    result_data = cast("dict[str, Any]", result)

    assert result_data["type"] == "form"
    assert result_data["step_id"] == "create_proxy"
    schema = result_data["data_schema"]
    assert schema({CONF_BACKING_ENTITY_ID: "sensor.source"}) == {
        CONF_BACKING_ENTITY_ID: "sensor.source",
        CONF_RUNNING_TOTAL: False,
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


async def test_management_menu_offers_creation_and_existing_devices(
    tmp_path: Path,
) -> None:
    """The first screen offers creation and modification as radio actions."""
    _, flow, _, _ = _flow(tmp_path)

    result = cast("dict[str, Any]", await flow.async_step_init())
    schema = result["data_schema"]
    action_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_ACTION
    )

    assert action_selector.config["options"] == [
        {"value": "create", "label": "Create new Logical Device"},
        {"value": "modify", "label": "Modify existing Logical Device"},
    ]
    assert action_selector.config["mode"] == "list"
    assert not any(key.schema == CONF_DEVICE_ID for key in schema.schema)


async def test_modify_action_routes_to_device_selection(tmp_path: Path) -> None:
    """Modification opens a dedicated logical-device selection step."""
    _, flow, _, _ = _flow(tmp_path)

    result = cast(
        "dict[str, Any]",
        await flow.async_step_init({CONF_ACTION: ACTION_MODIFY}),
    )

    assert result["type"] == "form"
    assert result["step_id"] == "select_device"


async def test_management_menu_sorts_logical_devices(tmp_path: Path) -> None:
    """The selection step sorts existing logical devices after creation."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = (
        LogicalDevice("device-z"),
        LogicalDevice("device-a"),
    )
    manager.device_names = {"device-z": "Zebra", "device-a": "Alpaca"}
    manager.device_area_names = {"device-z": None, "device-a": None}

    result = cast("dict[str, Any]", await flow.async_step_select_device())
    schema = result["data_schema"]
    device_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_DEVICE_ID
    )

    assert device_selector.config["options"] == [
        {"value": "device-a", "label": "Alpaca"},
        {"value": "device-z", "label": "Zebra"},
    ]
    assert device_selector.config["mode"] == "dropdown"


async def test_management_menu_without_devices_offers_only_creation(
    tmp_path: Path,
) -> None:
    """Modify stays hidden until a logical device exists."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = ()
    manager.device_names = {}
    manager.device_area_names = {}

    result = cast("dict[str, Any]", await flow.async_step_init())
    schema = result["data_schema"]
    action_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_ACTION
    )

    assert action_selector.config["options"] == [
        {"value": "create", "label": "Create new Logical Device"}
    ]
    assert not any(key.schema == CONF_DEVICE_ID for key in schema.schema)


async def test_logical_device_selector_qualifies_names_with_areas(
    tmp_path: Path,
) -> None:
    """Assigned areas disambiguate otherwise identical logical-device names."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = (
        LogicalDevice("north-heater"),
        LogicalDevice("unassigned-heater"),
        LogicalDevice("south-heater"),
    )
    manager.device_names = {
        "north-heater": "Heater",
        "unassigned-heater": "Heater",
        "south-heater": "Heater",
    }
    manager.device_area_names = {
        "north-heater": "North Wing",
        "unassigned-heater": None,
        "south-heater": "South Wing",
    }

    result = cast("dict[str, Any]", await flow.async_step_select_device())
    schema = result["data_schema"]
    device_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_DEVICE_ID
    )

    assert device_selector.config["options"] == [
        {"value": "unassigned-heater", "label": "Heater"},
        {"value": "north-heater", "label": "Heater (North Wing)"},
        {"value": "south-heater", "label": "Heater (South Wing)"},
    ]


async def test_device_action_menu_is_scoped_to_selected_device(
    tmp_path: Path,
) -> None:
    """The device screen separates creating and modifying proxy entities."""
    _, flow, _, _ = _flow(tmp_path)

    result = await _select_device(flow)
    schema = result["data_schema"]
    action_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_ACTION
    )

    assert result["step_id"] == "device"
    assert action_selector.config["options"] == [
        {"value": "edit_device_details", "label": "Edit device details"},
        {"value": "create_proxy", "label": "Create new Proxied Entity"},
        {"value": "modify_proxy", "label": "Modify existing Entity"},
    ]
    assert action_selector.config["mode"] == "list"


async def test_device_without_proxies_offers_only_proxy_creation(
    tmp_path: Path,
) -> None:
    """Proxy management actions stay hidden when the selected device has none."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.proxies = ()
    manager.proxy_names = {}

    result = await _select_device(flow)
    schema = result["data_schema"]
    action_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_ACTION
    )

    assert action_selector.config["options"] == [
        {"value": "edit_device_details", "label": "Edit device details"},
        {"value": "create_proxy", "label": "Create new Proxied Entity"},
    ]


async def test_edit_device_details_prefills_and_updates_registry_metadata(
    tmp_path: Path,
) -> None:
    """The device details form uses and updates registry-owned metadata."""
    _, flow, manager, _ = _flow(tmp_path)
    await _select_device(flow)

    form = cast(
        "dict[str, Any]",
        await flow.async_step_device({CONF_ACTION: ACTION_EDIT_DEVICE_DETAILS}),
    )

    assert form["step_id"] == "edit_device_details"
    assert form["data_schema"]({}) == {
        CONF_MANUFACTURER: "Acme",
        CONF_MODEL: "Controller",
        CONF_MODEL_ID: "CTRL-1",
        CONF_HARDWARE_VERSION: "2",
        CONF_SOFTWARE_VERSION: "3.1",
        CONF_SERIAL_NUMBER: "ABC123",
    }

    result = await flow.async_step_edit_device_details(
        {
            CONF_MANUFACTURER: "  ",
            CONF_MODEL: " Custom model ",
            CONF_MODEL_ID: " ",
            CONF_HARDWARE_VERSION: " rev B ",
            CONF_SOFTWARE_VERSION: "",
            CONF_SERIAL_NUMBER: " 1234 ",
        }
    )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.updated_details == [
        LogicalDeviceDetails(
            manufacturer="Logical Devices",
            model="Custom model",
            model_id=None,
            hardware_version="rev B",
            software_version=None,
            serial_number="1234",
        )
    ]


async def test_create_proxy_persists_registry_identity_and_reloads(
    tmp_path: Path,
) -> None:
    """A valid source is persisted with registry identity and appears at runtime."""
    _, flow, manager, config_entries = _flow(tmp_path)
    await _select_device(flow)
    registry = FakeEntityRegistry(FakeRegistryEntry("registry-id", "mqtt"))

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_create_proxy(
            {
                CONF_BACKING_ENTITY_ID: "sensor.source",
            }
        )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.created == [
        {
            "logical_device_id": "device-id",
            "platform": "sensor",
            "backing_entity_id": "sensor.source",
            "backing_entity_registry_id": "registry-id",
        }
    ]
    assert config_entries.reloads == ["config-entry-id"]


@pytest.mark.parametrize(
    "platform", ["number", "climate", "select", "button", "fan", "light", "cover"]
)
async def test_create_control_proxy_is_supported(tmp_path: Path, platform: str) -> None:
    """Supported control sources create matching proxy definitions."""
    _, flow, manager, _ = _flow(tmp_path)
    await _select_device(flow)
    registry = FakeEntityRegistry(FakeRegistryEntry("number-registry-id", "mqtt"))

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_create_proxy(
            {CONF_BACKING_ENTITY_ID: f"{platform}.heater"}
        )

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.created == [
        {
            "logical_device_id": "device-id",
            "platform": platform,
            "backing_entity_id": f"{platform}.heater",
            "backing_entity_registry_id": "number-registry-id",
        }
    ]


async def test_rebind_proxy_uses_two_steps_and_persists_registry_identity(
    tmp_path: Path,
) -> None:
    """A selected proxy can be rebound to a same-platform source."""
    _, flow, manager, config_entries = _flow(tmp_path)

    modify_proxy = await _select_proxy(flow)
    assert modify_proxy["type"] == "form"
    assert modify_proxy["step_id"] == "proxy"
    action_selector = next(iter(modify_proxy["data_schema"].schema.values()))
    assert action_selector.config["options"] == [
        {"value": "rebind_proxy", "label": "Change backing entity"},
        {"value": "unbind_proxy", "label": "Disconnect backing entity"},
        {"value": "delete_proxy", "label": "Delete Proxied Entity"},
    ]
    assert action_selector.config["mode"] == "list"

    select_source = await flow.async_step_proxy({CONF_ACTION: ACTION_REBIND_PROXY})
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


async def test_rebind_proxy_lists_only_selected_device_entities(tmp_path: Path) -> None:
    """The proxy dropdown sorts and scopes entities to the selected device."""
    _, flow, manager, _ = _flow(tmp_path)
    manager.logical_devices = (
        LogicalDevice("water"),
        LogicalDevice("battery"),
    )
    manager.device_names = {"water": "Water Pump", "battery": "Battery Bank"}
    manager.device_area_names = {"water": None, "battery": None}
    manager.proxies = (
        ProxyDefinition(
            id="water-voltage",
            logical_device_id="water",
            platform="sensor",
            backing_entity_id="sensor.water_voltage",
        ),
        ProxyDefinition(
            id="battery-temperature",
            logical_device_id="battery",
            platform="sensor",
            backing_entity_id="sensor.battery_temperature",
        ),
        ProxyDefinition(
            id="water-current",
            logical_device_id="water",
            platform="sensor",
            backing_entity_id="sensor.water_current",
        ),
        ProxyDefinition(
            id="battery-charge",
            logical_device_id="battery",
            platform="sensor",
            backing_entity_id="sensor.battery_charge",
        ),
    )
    manager.proxy_names = {
        "water-voltage": "Voltage",
        "battery-temperature": "Temperature",
        "water-current": "Current",
        "battery-charge": "Charge",
    }

    await _select_device(flow, "battery")
    await flow.async_step_device({CONF_ACTION: ACTION_MODIFY_PROXY})
    result = cast("dict[str, Any]", await flow.async_step_select_proxy())
    schema = result["data_schema"]
    proxy_selector = next(
        field for key, field in schema.schema.items() if key.schema == CONF_PROXY_ID
    )

    assert proxy_selector.config["options"] == [
        {"value": "battery-charge", "label": "Charge"},
        {
            "value": "battery-temperature",
            "label": "Temperature",
        },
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
    await _select_proxy(flow)
    await flow.async_step_proxy({CONF_ACTION: ACTION_REBIND_PROXY})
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

    await _select_proxy(flow)
    form = await flow.async_step_proxy({CONF_ACTION: ACTION_DELETE_PROXY})
    form_data = cast("dict[str, Any]", form)
    assert form_data["type"] == "form"
    assert form_data["step_id"] == "delete_proxy"
    assert form_data["description_placeholders"] == {
        "warning": "This removes the proxy entity but not its backing entity."
    }
    assert form_data["data_schema"]({}) == {}

    result = await flow.async_step_delete_proxy({})

    assert cast("dict[str, Any]", result)["type"] == "create_entry"
    assert manager.deleted == ["proxy-id"]
    assert config_entries.reloads == []


@pytest.mark.parametrize(
    ("backing_entity_id", "registry_entry"),
    [
        ("lock.unsupported", FakeRegistryEntry("registry-id", "mqtt")),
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
    await _select_device(flow)
    registry = FakeEntityRegistry(registry_entry)

    with patch.object(er, "async_get", return_value=registry):
        result = await flow.async_step_create_proxy(
            {
                CONF_BACKING_ENTITY_ID: backing_entity_id,
            }
        )
    result_data = cast("dict[str, Any]", result)

    assert result_data["type"] == "form"
    assert result_data["errors"] == {"base": "invalid_backing_entity"}
    assert manager.created == []
    assert config_entries.reloads == []
