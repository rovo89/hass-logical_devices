"""Tests for logical-device and proxy lifecycle management."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, call, patch

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN, SIGNAL_UPDATED
from custom_components.logical_devices.manager import (
    BackingRef,
    LogicalDeviceDetails,
    LogicalDeviceManager,
    NewProxy,
)
from custom_components.logical_devices.models import (
    IntegrationData,
    InvalidStoredDataError,
    LogicalDevice,
    ProxyDefinition,
)

if TYPE_CHECKING:
    from pathlib import Path

    from custom_components.logical_devices.models import ProxyPlatform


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


# Creating the device, creating, rebinding, and disconnecting a proxy, a batch of
# bindings, and deleting the proxy and the device save once each.
SAVES = 7


def _new_proxy(
    platform: ProxyPlatform = "sensor",
    entity_id: str | None = None,
    **kwargs: Any,
) -> NewProxy:
    """Create a proxy to create, backed by a registry entity of the platform."""
    entity_id = entity_id or f"{platform}.source"
    return NewProxy(
        platform=platform,
        backing=BackingRef(entity_id, f"registry-{entity_id}"),
        **kwargs,
    )


def _manager_with(
    hass: HomeAssistant,
    store: FakeStore,
    *,
    proxies: tuple[ProxyDefinition, ...] = (),
) -> tuple[LogicalDeviceManager, LogicalDevice]:
    """Create a manager that holds one logical device and the given proxies."""
    manager = LogicalDeviceManager(hass, "config-entry-id")
    logical_device = LogicalDevice("device-id")
    object.__setattr__(
        manager,
        "_data",
        IntegrationData(logical_devices=(logical_device,), proxies=proxies),
    )
    object.__setattr__(manager, "_store", store)
    return manager, logical_device


async def test_create_proxy_can_start_disconnected(tmp_path: Path) -> None:
    """A proxy created unbound keeps its backing entity as a template."""
    hass = _hass(tmp_path)
    store = FakeStore()
    manager, logical_device = _manager_with(hass, store)

    proxy = await manager.async_create_proxy(
        logical_device.id,
        platform="sensor",
        backing_entity_id="sensor.meter",
        backing_entity_registry_id="registry-id",
        running_total_unit="kWh",
        bound=False,
    )

    assert proxy.bound is False
    assert proxy.binding_generation == 0
    assert (proxy.backing_entity_id, proxy.backing_entity_registry_id) == (
        "sensor.meter",
        "registry-id",
    )
    assert proxy.running_total_unit == "kWh"
    assert store.saved[-1]["proxies"] == [proxy.as_dict()]


async def test_create_proxies_persists_all_proxies_with_one_save(
    tmp_path: Path,
) -> None:
    """Several proxies, bound or not, are created by a single save."""
    hass = _hass(tmp_path)
    store = FakeStore()
    manager, logical_device = _manager_with(hass, store)

    created = await manager.async_create_proxies(
        logical_device.id,
        [
            _new_proxy("switch"),
            _new_proxy("sensor", bound=False),
            _new_proxy("sensor", "sensor.meter", running_total_unit="kWh"),
        ],
    )

    assert [(p.platform, p.bound, p.running_total) for p in created] == [
        ("switch", True, False),
        ("sensor", False, False),
        ("sensor", True, True),
    ]
    assert len({proxy.id for proxy in created}) == len(created)
    assert {proxy.logical_device_id for proxy in created} == {logical_device.id}
    assert manager.proxies == created
    assert len(store.saved) == 1
    assert store.saved[0]["proxies"] == [proxy.as_dict() for proxy in created]


async def test_create_proxies_changes_nothing_when_one_is_invalid(
    tmp_path: Path,
) -> None:
    """A batch is created completely or not at all."""
    hass = _hass(tmp_path)
    store = FakeStore()
    manager, logical_device = _manager_with(hass, store)
    mismatch = NewProxy(platform="switch", backing=BackingRef("sensor.source"))

    with pytest.raises(InvalidStoredDataError):
        await manager.async_create_proxies(
            logical_device.id, [_new_proxy("switch"), mismatch]
        )
    with pytest.raises(KeyError):
        await manager.async_create_proxies("unknown", [_new_proxy("switch")])

    assert manager.proxies == ()
    assert store.saved == []
    assert await manager.async_create_proxies(logical_device.id, []) == ()
    assert store.saved == []


async def test_create_with_proxies_saves_once_and_uses_the_user_name_and_area(
    hass: HomeAssistant,
) -> None:
    """A device with its first proxies is persisted at once, named in the registry."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Garten")
    manager = LogicalDeviceManager(hass, entry.entry_id)
    store = FakeStore()
    object.__setattr__(manager, "_store", store)

    logical_device = await manager.async_create(
        name="Herrnhuter Stern",
        area_id=area.id,
        proxies=[_new_proxy("switch"), _new_proxy("sensor", bound=False)],
    )

    assert len(store.saved) == 1
    assert [proxy.logical_device_id for proxy in manager.proxies] == [
        logical_device.id
    ] * 2
    device_id = manager.get_device_id(logical_device.id)
    assert device_id is not None
    registered = dr.async_get(hass).async_get(device_id)
    assert registered is not None
    # The integration's own name stays, the user's name is layered on top.
    assert (registered.name, registered.name_by_user) == (
        "Logical Device",
        "Herrnhuter Stern",
    )
    assert registered.area_id == area.id
    assert manager.get_name(logical_device.id) == "Herrnhuter Stern"
    assert manager.get_area_name(logical_device.id) == "Garten"
    with pytest.raises(KeyError):
        manager.get_device_id("unknown")


async def test_create_with_an_invalid_proxy_creates_no_logical_device(
    tmp_path: Path,
) -> None:
    """The logical device is not created when one of its proxies is invalid."""
    hass = _hass(tmp_path)
    manager = LogicalDeviceManager(hass, "config-entry-id")
    store = FakeStore()
    object.__setattr__(manager, "_store", store)
    mismatch = NewProxy(platform="switch", backing=BackingRef("sensor.source"))

    with pytest.raises(InvalidStoredDataError):
        await manager.async_create(proxies=[mismatch])

    assert manager.logical_devices == ()
    assert store.saved == []


async def test_apply_bindings_changes_several_proxies_with_one_save(
    tmp_path: Path,
) -> None:
    """Connecting, changing, and disconnecting happen in a single save."""
    hass = _hass(tmp_path)
    store = FakeStore()
    connected = _proxy("connected", "device-id", "switch")
    moved = _proxy("moved", "device-id", "sensor")
    disconnected = ProxyDefinition.from_dict(
        {**_proxy("disconnected", "device-id", "sensor").as_dict(), "bound": False}
    )
    untouched = _proxy("untouched", "device-id", "switch")
    manager, _ = _manager_with(
        hass, store, proxies=(connected, moved, disconnected, untouched)
    )

    changed = await manager.async_apply_bindings(
        {
            "moved": BackingRef("sensor.other", "other-registry-id"),
            "connected": None,
            "disconnected": BackingRef("sensor.again"),
        }
    )

    assert [proxy.id for proxy in changed] == ["moved", "connected", "disconnected"]
    assert len(store.saved) == 1
    connected_now, moved_now, disconnected_now, untouched_now = manager.proxies
    assert (moved_now.backing_entity_id, moved_now.backing_entity_registry_id) == (
        "sensor.other",
        "other-registry-id",
    )
    assert (moved_now.bound, moved_now.binding_generation) == (True, 1)
    assert (connected_now.bound, connected_now.binding_generation) == (False, 1)
    assert connected_now.backing_entity_id == connected.backing_entity_id
    assert (disconnected_now.bound, disconnected_now.binding_generation) == (True, 1)
    assert disconnected_now.backing_entity_registry_id is None
    assert untouched_now == untouched
    assert store.saved[0]["proxies"] == [proxy.as_dict() for proxy in manager.proxies]


async def test_apply_bindings_changes_nothing_when_one_binding_is_invalid(
    tmp_path: Path,
) -> None:
    """A batch with an unknown proxy or an unfit backing entity changes nothing."""
    hass = _hass(tmp_path)
    store = FakeStore()
    switch = _proxy("switch-proxy", "device-id", "switch")
    sensor = _proxy("sensor-proxy", "device-id", "sensor")
    manager, _ = _manager_with(hass, store, proxies=(switch, sensor))

    with pytest.raises(KeyError):
        await manager.async_apply_bindings(
            {"switch-proxy": BackingRef("switch.other"), "unknown": None}
        )
    with pytest.raises(InvalidStoredDataError):
        await manager.async_apply_bindings(
            {
                "switch-proxy": BackingRef("switch.other"),
                "sensor-proxy": BackingRef("switch.wrong_platform"),
            }
        )

    assert manager.proxies == (switch, sensor)
    assert store.saved == []


async def test_apply_bindings_without_changes_does_not_save(tmp_path: Path) -> None:
    """Disconnecting disconnected proxies and an empty batch are no changes."""
    hass = _hass(tmp_path)
    store = FakeStore()
    disconnected = ProxyDefinition.from_dict(
        {**_proxy("proxy-id", "device-id", "switch").as_dict(), "bound": False}
    )
    manager, _ = _manager_with(hass, store, proxies=(disconnected,))

    assert await manager.async_apply_bindings({"proxy-id": None}) == ()
    assert await manager.async_apply_bindings({}) == ()

    assert store.saved == []
    assert manager.proxies == (disconnected,)


async def test_every_save_notifies_subscribers_once(hass: HomeAssistant) -> None:
    """Subscribers hear about each saved change, and a batch counts as one."""
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    manager = LogicalDeviceManager(hass, entry.entry_id)
    store = FakeStore()
    object.__setattr__(manager, "_store", store)
    updates: list[int] = []

    @callback
    def record() -> None:
        updates.append(len(store.saved))

    async_dispatcher_connect(hass, SIGNAL_UPDATED, record)

    with patch.object(hass.config_entries, "async_schedule_reload"):
        logical_device = await manager.async_create(proxies=[_new_proxy("switch")])
        proxy = await manager.async_create_proxy(
            logical_device.id,
            platform="switch",
            backing_entity_id="switch.second",
            backing_entity_registry_id=None,
        )
        await manager.async_rebind_proxy(
            proxy.id, backing_entity_id="switch.third", backing_entity_registry_id=None
        )
        await manager.async_unbind_proxy(proxy.id)
        await manager.async_unbind_proxy(proxy.id)  # Nothing changes, nothing is saved.
        await manager.async_apply_bindings(
            {proxy.id: BackingRef("switch.fourth"), manager.proxies[0].id: None}
        )
        await manager.async_delete_proxy(proxy.id)
        await manager.async_delete(logical_device.id)
    await hass.async_block_till_done()

    # One notification per save, sent after the data was written.
    assert len(store.saved) == SAVES
    assert updates == list(range(1, SAVES + 1))
