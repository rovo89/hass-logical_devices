"""Tests for logical-device and proxy lifecycle management."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, call, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.manager import (
    LogicalDeviceDetails,
    LogicalDeviceManager,
)
from custom_components.logical_devices.models import (
    IntegrationData,
    LogicalDevice,
    ProxyDefinition,
)

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FakeDeviceEntry:
    """Minimal logical-device registry entry."""

    id: str


class FakeDeviceRegistry:
    """Record logical-device registry removals."""

    def __init__(self, logical_device_id: str) -> None:
        """Initialize the registry with one logical device."""
        self.logical_device_id = logical_device_id
        self.removed: list[str] = []

    def async_get_device_by_identifier(
        self,
        identifier: tuple[str, str],
        config_entry_id: str,
    ) -> FakeDeviceEntry | None:
        """Return the configured logical-device entry."""
        if (
            identifier == (DOMAIN, self.logical_device_id)
            and config_entry_id == "config-entry-id"
        ):
            return FakeDeviceEntry("device-registry-id")
        return None

    def async_remove_device(self, device_id: str) -> None:
        """Record a device removal."""
        self.removed.append(device_id)


@dataclass
class FakeMetadataDeviceEntry:
    """Mutable logical-device metadata owned by Home Assistant."""

    id: str
    name: str | None
    name_by_user: str | None = None
    area_id: str | None = None
    manufacturer: str | None = "Logical Devices"
    model: str | None = "Logical Device"
    model_id: str | None = None
    hw_version: str | None = None
    sw_version: str | None = None
    serial_number: str | None = None


class FakeMetadataDeviceRegistry:
    """Create and resolve one logical device with native metadata."""

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self.identifier: tuple[str, str] | None = None
        self.entry: FakeMetadataDeviceEntry | None = None

    def async_get_device_by_identifier(
        self,
        identifier: tuple[str, str],
        config_entry_id: str,
    ) -> FakeMetadataDeviceEntry | None:
        """Resolve the entry by its integration identity."""
        if config_entry_id == "config-entry-id" and identifier == self.identifier:
            return self.entry
        return None

    def async_get_or_create(
        self,
        *,
        config_entry_id: str,
        identifiers: set[tuple[str, str]],
        manufacturer: str,
        model: str,
        name: str | None,
    ) -> FakeMetadataDeviceEntry:
        """Create the registry-owned metadata entry."""
        assert config_entry_id == "config-entry-id"
        assert manufacturer == "Logical Devices"
        assert model == "Logical Device"
        self.identifier = next(iter(identifiers))
        self.entry = FakeMetadataDeviceEntry("registry-id", name)
        return self.entry

    def async_update_device(  # noqa: PLR0913
        self,
        device_id: str,
        *,
        area_id: str | None = None,
        manufacturer: str | None = None,
        model: str | None = None,
        model_id: str | None = None,
        hw_version: str | None = None,
        sw_version: str | None = None,
        serial_number: str | None = None,
    ) -> FakeMetadataDeviceEntry | None:
        """Assign native device metadata."""
        if self.entry is None or device_id != self.entry.id:
            return None
        self.entry.area_id = area_id
        if manufacturer is not None:
            self.entry.manufacturer = manufacturer
        if model is not None:
            self.entry.model = model
        self.entry.model_id = model_id
        self.entry.hw_version = hw_version
        self.entry.sw_version = sw_version
        self.entry.serial_number = serial_number
        return self.entry


@dataclass(frozen=True)
class FakeAreaEntry:
    """Minimal area-registry metadata."""

    name: str


class FakeAreaRegistry:
    """Resolve one area by registry identity."""

    def async_get_area(self, area_id: str) -> FakeAreaEntry | None:
        """Return the configured area when its identity matches."""
        return FakeAreaEntry("North Wing") if area_id == "north-wing" else None


class FakeEntityRegistry:
    """Record proxy entity-registry removals."""

    def __init__(self, entity_ids: dict[tuple[str, str, str], str]) -> None:
        """Initialize known proxy registry identities."""
        self.entity_ids = entity_ids
        self.removed: list[str] = []

    def async_get_entity_id(
        self, domain: str, platform: str, unique_id: str
    ) -> str | None:
        """Resolve an entity ID from its registry identity."""
        return self.entity_ids.get((domain, platform, unique_id))

    def async_remove(self, entity_id: str) -> None:
        """Record an entity removal."""
        self.removed.append(entity_id)


@dataclass
class FakeProxyRegistryEntry:
    """Minimal proxy registry entry with a native display name."""

    entity_name: str


class FakeProxyNameRegistry:
    """Resolve one proxy's native entity-registry name."""

    def async_get_entity_id(
        self, domain: str, platform: str, unique_id: str
    ) -> str | None:
        """Resolve the configured proxy identity."""
        if (domain, platform, unique_id) == ("sensor", DOMAIN, "proxy-id"):
            return "sensor.proxy"
        return None

    def async_get(self, entity_id: str) -> FakeProxyRegistryEntry | None:
        """Return the configured proxy registry entry."""
        if entity_id == "sensor.proxy":
            return FakeProxyRegistryEntry("Native proxy name")
        return None


class FakeStore:
    """Capture manager persistence writes."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        """Initialize an empty write log."""
        self.initial = initial
        self.saved: list[dict[str, Any]] = []

    async def async_load(self) -> dict[str, Any] | None:
        """Return configured persisted integration data."""
        return self.initial

    async def async_save(self, data: dict[str, Any]) -> None:
        """Record persisted integration data."""
        self.saved.append(data)


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


def _proxy(
    proxy_id: str,
    logical_device_id: str,
    platform: str,
) -> ProxyDefinition:
    """Create a persisted proxy definition for lifecycle tests."""
    return ProxyDefinition.from_dict(
        {
            "id": proxy_id,
            "logical_device_id": logical_device_id,
            "platform": platform,
            "backing_entity_id": f"{platform}.source",
            "backing_entity_registry_id": None,
        }
    )


async def test_load_reconciles_every_stored_logical_device(tmp_path: Path) -> None:
    """Loading stored definitions reconciles each logical device into the registry."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    devices = (
        LogicalDevice("first-device"),
        LogicalDevice("second-device"),
    )
    object.__setattr__(
        manager,
        "_store",
        FakeStore(IntegrationData(logical_devices=devices).as_dict()),
    )
    register_device = Mock()
    object.__setattr__(manager, "_register_device", register_device)

    await manager.async_load()

    assert manager.logical_devices == devices
    assert register_device.call_args_list == [
        call(devices[0]),
        call(devices[1]),
    ]


async def test_create_persists_only_identity_and_registers_native_metadata(
    tmp_path: Path,
) -> None:
    """Names and areas live only in Home Assistant's device registry."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    store = FakeStore()
    object.__setattr__(manager, "_store", store)
    registry = FakeMetadataDeviceRegistry()

    with patch.object(dr, "async_get", return_value=registry):
        logical_device = await manager.async_create()

    assert store.saved == [
        {
            "logical_devices": [{"id": logical_device.id}],
            "proxies": [],
        }
    ]
    assert registry.identifier == (DOMAIN, logical_device.id)
    assert registry.entry is not None
    assert registry.entry.name == "Logical Device"
    assert registry.entry.area_id is None


async def test_get_name_uses_native_user_name(tmp_path: Path) -> None:
    """Logical-device presentation resolves from Home Assistant metadata."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,)),
    )
    registry = FakeMetadataDeviceRegistry()
    registry.identifier = (DOMAIN, logical_device.id)
    registry.entry = FakeMetadataDeviceEntry(
        "registry-id",
        "Integration name",
        name_by_user="User name",
    )

    with patch.object(dr, "async_get", return_value=registry):
        assert manager.get_name(logical_device.id) == "User name"


async def test_get_area_name_uses_native_area_registry(tmp_path: Path) -> None:
    """Logical-device area presentation resolves from Home Assistant metadata."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,)),
    )
    registry = FakeMetadataDeviceRegistry()
    registry.identifier = (DOMAIN, logical_device.id)
    registry.entry = FakeMetadataDeviceEntry(
        "registry-id",
        "Heater",
        area_id="north-wing",
    )

    with (
        patch.object(dr, "async_get", return_value=registry),
        patch.object(ar, "async_get", return_value=FakeAreaRegistry()),
    ):
        assert manager.get_area_name(logical_device.id) == "North Wing"
        registry.entry.area_id = None
        assert manager.get_area_name(logical_device.id) is None
        registry.entry.area_id = "removed-area"
        assert manager.get_area_name(logical_device.id) is None


async def test_device_details_are_read_and_updated_in_device_registry(
    tmp_path: Path,
) -> None:
    """Descriptive metadata remains registry-owned and supports clearing fields."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,)),
    )
    registry = FakeMetadataDeviceRegistry()
    registry.identifier = (DOMAIN, logical_device.id)
    registry.entry = FakeMetadataDeviceEntry(
        "registry-id",
        "Heater",
        manufacturer="Acme",
        model="Controller",
        model_id="old-model-id",
        hw_version="1",
        sw_version="2",
        serial_number="old-serial",
    )

    with patch.object(dr, "async_get", return_value=registry):
        assert manager.get_details(logical_device.id) == LogicalDeviceDetails(
            manufacturer="Acme",
            model="Controller",
            model_id="old-model-id",
            hardware_version="1",
            software_version="2",
            serial_number="old-serial",
        )
        manager.update_details(
            logical_device.id,
            LogicalDeviceDetails(
                manufacturer="New maker",
                model="New model",
                hardware_version="3",
            ),
        )

    assert registry.entry.manufacturer == "New maker"
    assert registry.entry.model == "New model"
    assert registry.entry.model_id is None
    assert registry.entry.hw_version == "3"
    assert registry.entry.sw_version is None
    assert registry.entry.serial_number is None


async def test_reload_preserves_stored_proxy_identity(tmp_path: Path) -> None:
    """Fresh managers reconstruct the same proxy identity across a reload boundary."""
    hass = _hass(tmp_path)
    logical_device = LogicalDevice("device-id")
    proxy = _proxy("stable-proxy-id", logical_device.id, "sensor")
    stored = IntegrationData(
        logical_devices=(logical_device,),
        proxies=(proxy,),
    ).as_dict()
    loaded_proxies: list[ProxyDefinition] = []

    for _ in range(2):
        manager = LogicalDeviceManager(hass, "config-entry-id")
        object.__setattr__(manager, "_store", FakeStore(stored))
        object.__setattr__(manager, "_register_device", Mock())

        await manager.async_load()
        loaded_proxies.append(manager.proxies[0])

    assert loaded_proxies == [proxy, proxy]
    assert loaded_proxies[0].id == "stable-proxy-id"


async def test_delete_logical_device_cleans_up_live_proxy_lifecycle(
    tmp_path: Path,
) -> None:
    """Deleting a device removes its proxy registry entries and reloads runtime."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    deleted_device = LogicalDevice("deleted-device")
    retained_device = LogicalDevice("retained-device")
    deleted_proxies = (
        _proxy("sensor-proxy", deleted_device.id, "sensor"),
        _proxy("binary-proxy", deleted_device.id, "binary_sensor"),
        _proxy("number-proxy", deleted_device.id, "number"),
        _proxy("switch-proxy", deleted_device.id, "switch"),
    )
    retained_proxy = _proxy("retained-proxy", retained_device.id, "sensor")
    data = IntegrationData(
        logical_devices=(deleted_device, retained_device),
        proxies=(*deleted_proxies, retained_proxy),
    )
    store = FakeStore()
    object.__setattr__(manager, "_data", data)
    object.__setattr__(manager, "_store", store)
    entity_registry = FakeEntityRegistry(
        {
            (proxy.platform, DOMAIN, proxy.id): f"{proxy.platform}.{proxy.id}"
            for proxy in (*deleted_proxies, retained_proxy)
        }
    )
    device_registry = FakeDeviceRegistry(deleted_device.id)
    schedule_reload = Mock()
    object.__setattr__(
        hass,
        "config_entries",
        Mock(async_schedule_reload=schedule_reload),
    )

    with (
        patch.object(er, "async_get", return_value=entity_registry),
        patch.object(dr, "async_get", return_value=device_registry),
    ):
        await manager.async_delete(deleted_device.id)

    assert manager.logical_devices == (retained_device,)
    assert manager.proxies == (retained_proxy,)
    assert (
        store.saved[-1]
        == IntegrationData(
            logical_devices=(retained_device,),
            proxies=(retained_proxy,),
        ).as_dict()
    )
    assert entity_registry.removed == [
        "sensor.sensor-proxy",
        "binary_sensor.binary-proxy",
        "number.number-proxy",
        "switch.switch-proxy",
    ]
    assert "sensor.retained-proxy" not in entity_registry.removed
    assert device_registry.removed == ["device-registry-id"]
    schedule_reload.assert_called_once_with("config-entry-id")


async def test_delete_empty_logical_device_does_not_reload_platforms(
    tmp_path: Path,
) -> None:
    """Deleting a device without proxies does not perform a needless reload."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("empty-device")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,)),
    )
    object.__setattr__(manager, "_store", FakeStore())
    entity_registry = FakeEntityRegistry({})
    device_registry = FakeDeviceRegistry(logical_device.id)
    schedule_reload = Mock()
    object.__setattr__(
        hass,
        "config_entries",
        Mock(async_schedule_reload=schedule_reload),
    )

    with (
        patch.object(er, "async_get", return_value=entity_registry),
        patch.object(dr, "async_get", return_value=device_registry),
    ):
        await manager.async_delete(logical_device.id)

    assert manager.logical_devices == ()
    assert device_registry.removed == ["device-registry-id"]
    assert entity_registry.removed == []
    schedule_reload.assert_not_called()


async def test_rebind_proxy_changes_only_backing_reference(tmp_path: Path) -> None:
    """Rebinding preserves proxy identity, platform, and device assignment."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    original = _proxy("proxy-id", logical_device.id, "sensor")
    store = FakeStore()
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(
            logical_devices=(logical_device,),
            proxies=(original,),
        ),
    )
    object.__setattr__(manager, "_store", store)

    rebound = await manager.async_rebind_proxy(
        original.id,
        backing_entity_id="sensor.new_source",
        backing_entity_registry_id="new-registry-id",
    )

    assert rebound.backing_entity_id == "sensor.new_source"
    assert rebound.backing_entity_registry_id == "new-registry-id"
    assert rebound.bound is True
    assert rebound.binding_generation == original.binding_generation + 1
    assert rebound.id == original.id
    assert rebound.logical_device_id == original.logical_device_id
    assert rebound.platform == original.platform
    assert manager.proxies == (rebound,)
    assert (
        store.saved[-1]
        == IntegrationData(
            logical_devices=(logical_device,),
            proxies=(rebound,),
        ).as_dict()
    )


async def test_get_proxy_name_uses_native_entity_registry(tmp_path: Path) -> None:
    """Proxy presentation resolves from Home Assistant's entity registry."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    proxy = _proxy("proxy-id", logical_device.id, "sensor")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,), proxies=(proxy,)),
    )

    with patch.object(er, "async_get", return_value=FakeProxyNameRegistry()):
        assert manager.get_proxy_name(proxy.id) == "Native proxy name"


async def test_delete_proxy_cleans_up_registry_and_runtime(tmp_path: Path) -> None:
    """Deleting a proxy removes its definition, registry entry, and live runtime."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    deleted = _proxy("deleted-proxy", logical_device.id, "sensor")
    retained = _proxy("retained-proxy", logical_device.id, "switch")
    store = FakeStore()
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(
            logical_devices=(logical_device,),
            proxies=(deleted, retained),
        ),
    )
    object.__setattr__(manager, "_store", store)
    entity_registry = FakeEntityRegistry(
        {
            (deleted.platform, DOMAIN, deleted.id): "sensor.deleted_proxy",
            (retained.platform, DOMAIN, retained.id): "switch.retained_proxy",
        }
    )
    schedule_reload = Mock()
    object.__setattr__(
        hass,
        "config_entries",
        Mock(async_schedule_reload=schedule_reload),
    )

    with patch.object(er, "async_get", return_value=entity_registry):
        await manager.async_delete_proxy(deleted.id)

    assert manager.logical_devices == (logical_device,)
    assert manager.proxies == (retained,)
    assert (
        store.saved[-1]
        == IntegrationData(
            logical_devices=(logical_device,),
            proxies=(retained,),
        ).as_dict()
    )
    assert entity_registry.removed == ["sensor.deleted_proxy"]
    assert "switch.retained_proxy" not in entity_registry.removed
    schedule_reload.assert_called_once_with("config-entry-id")


async def test_delete_proxy_without_registry_entry_still_reloads(
    tmp_path: Path,
) -> None:
    """A missing registry entry does not prevent storage and runtime cleanup."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    proxy = _proxy("proxy-id", logical_device.id, "sensor")
    store = FakeStore()
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(
            logical_devices=(logical_device,),
            proxies=(proxy,),
        ),
    )
    object.__setattr__(manager, "_store", store)
    entity_registry = FakeEntityRegistry({})
    schedule_reload = Mock()
    object.__setattr__(
        hass,
        "config_entries",
        Mock(async_schedule_reload=schedule_reload),
    )

    with patch.object(er, "async_get", return_value=entity_registry):
        await manager.async_delete_proxy(proxy.id)

    assert manager.proxies == ()
    assert entity_registry.removed == []
    schedule_reload.assert_called_once_with("config-entry-id")


async def test_unbind_and_reconnect_preserve_identity(tmp_path: Path) -> None:
    """Disconnecting and reconnecting keep the proxy identity."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    original = _proxy("proxy-id", logical_device.id, "switch")
    store = FakeStore()
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(
            logical_devices=(logical_device,),
            proxies=(original,),
        ),
    )
    object.__setattr__(manager, "_store", store)

    unbound = await manager.async_unbind_proxy(original.id)

    assert unbound.bound is False
    assert unbound.binding_generation == original.binding_generation + 1
    assert unbound.backing_entity_id == original.backing_entity_id
    assert unbound.id == original.id
    assert manager.proxies == (unbound,)
    assert (
        store.saved[-1]
        == IntegrationData(
            logical_devices=(logical_device,),
            proxies=(unbound,),
        ).as_dict()
    )

    saves = len(store.saved)
    assert await manager.async_unbind_proxy(original.id) == unbound
    assert len(store.saved) == saves

    reconnected = await manager.async_rebind_proxy(
        original.id,
        backing_entity_id=original.backing_entity_id,
        backing_entity_registry_id=None,
    )

    assert reconnected.bound is True
    assert reconnected.binding_generation == unbound.binding_generation + 1
    assert reconnected.id == original.id
    assert manager.proxies == (reconnected,)


async def test_create_running_total_proxy_stores_its_unit(tmp_path: Path) -> None:
    """A running-total proxy is created with its fixed unit."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    store = FakeStore()
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,)),
    )
    object.__setattr__(manager, "_store", store)

    proxy = await manager.async_create_proxy(
        logical_device.id,
        platform="sensor",
        backing_entity_id="sensor.meter",
        backing_entity_registry_id=None,
        running_total_unit="kWh",
    )

    assert proxy.running_total is True
    assert proxy.running_total_unit == "kWh"
    assert proxy.binding_generation == 0
    assert manager.proxies == (proxy,)
    assert store.saved[-1]["proxies"] == [proxy.as_dict()]
