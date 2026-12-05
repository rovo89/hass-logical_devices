"""Logical device lifecycle manager."""

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import Undefined

from .const import DOMAIN, MANUFACTURER, MODEL, SIGNAL_UPDATED
from .models import IntegrationData, LogicalDevice, ProxyDefinition, ProxyPlatform
from .proxy_name import resolve_proxy_name

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

STORAGE_VERSION = 1


@dataclass(frozen=True, slots=True)
class LogicalDeviceDetails:
    """Descriptive metadata stored in Home Assistant's device registry."""

    manufacturer: str
    model: str
    model_id: str | None = None
    hardware_version: str | None = None
    software_version: str | None = None
    serial_number: str | None = None


@dataclass(frozen=True, slots=True)
class BackingRef:
    """A reference to a backing entity: its entity ID and registry identity."""

    entity_id: str
    registry_id: str | None = None


@dataclass(frozen=True, slots=True)
class NewProxy:
    """A proxy to create.

    An unbound proxy keeps its backing entity as a template only: the platform,
    the unit of a running total, and the initial name.
    """

    platform: ProxyPlatform
    backing: BackingRef
    running_total_unit: str | None = None
    bound: bool = True


class LogicalDeviceManager:
    """Own persistent definitions and Home Assistant device entries.

    Batch operations build every new definition before they change anything and
    persist the result with a single save, so a batch is applied completely or not
    at all. Every save notifies subscribers through the dispatcher.
    """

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

    @property
    def proxies(self) -> tuple[ProxyDefinition, ...]:
        """Return all proxy definitions in stable storage order."""
        return self._data.proxies

    async def async_load(self) -> None:
        """Load definitions and reconcile their device registry entries."""
        stored = await self._store.async_load()
        self._data = IntegrationData.from_dict(stored or {})
        for logical_device in self._data.logical_devices:
            self._register_device(logical_device)

    async def async_create(
        self,
        *,
        name: str | None = None,
        area_id: str | None = None,
        proxies: Sequence[NewProxy] = (),
    ) -> LogicalDevice:
        """Create and register a logical device, optionally with its first proxies.

        The device and its proxies are persisted by one save. A name and an area are
        written to the device registry, which stays authoritative for both.
        """
        logical_device = LogicalDevice(id=uuid4().hex)
        created = tuple(
            self._new_proxy_definition(logical_device.id, proxy) for proxy in proxies
        )
        self._data = replace(
            self._data,
            logical_devices=(*self._data.logical_devices, logical_device),
            proxies=(*self._data.proxies, *created),
        )
        await self._async_save()
        entry = self._register_device(logical_device, name=MODEL)
        if name is not None or area_id is not None:
            dr.async_get(self._hass).async_update_device(
                entry.id,
                name_by_user=name if name is not None else Undefined,
                area_id=area_id if area_id is not None else Undefined,
            )
        return logical_device

    async def async_delete(self, logical_device_id: str) -> None:
        """Delete a logical device and all of its persisted and live proxies."""
        self.get(logical_device_id)
        removed_proxies = tuple(
            proxy
            for proxy in self._data.proxies
            if proxy.logical_device_id == logical_device_id
        )
        self._data = replace(
            self._data,
            logical_devices=tuple(
                item
                for item in self._data.logical_devices
                if item.id != logical_device_id
            ),
            proxies=tuple(
                proxy
                for proxy in self._data.proxies
                if proxy.logical_device_id != logical_device_id
            ),
        )
        await self._async_save()

        entity_registry = er.async_get(self._hass)
        for proxy in removed_proxies:
            if entity_id := entity_registry.async_get_entity_id(
                proxy.platform, DOMAIN, proxy.id
            ):
                entity_registry.async_remove(entity_id)

        device_registry = dr.async_get(self._hass)
        if entry := device_registry.async_get_device_by_identifier(
            (DOMAIN, logical_device_id),
            self._config_entry_id,
        ):
            device_registry.async_remove_device(entry.id)

        if removed_proxies:
            self._hass.config_entries.async_schedule_reload(self._config_entry_id)

    def get(self, logical_device_id: str) -> LogicalDevice:
        """Return a logical device or raise KeyError."""
        for logical_device in self._data.logical_devices:
            if logical_device.id == logical_device_id:
                return logical_device
        raise KeyError(logical_device_id)

    def get_device_id(self, logical_device_id: str) -> str | None:
        """Return a logical device's device registry ID, if it is registered."""
        self.get(logical_device_id)
        entry = dr.async_get(self._hass).async_get_device_by_identifier(
            (DOMAIN, logical_device_id),
            self._config_entry_id,
        )
        return entry.id if entry is not None else None

    def get_name(self, logical_device_id: str) -> str:
        """Return a logical device's Home Assistant registry display name."""
        self.get(logical_device_id)
        entry = dr.async_get(self._hass).async_get_device_by_identifier(
            (DOMAIN, logical_device_id),
            self._config_entry_id,
        )
        if entry is None:
            return logical_device_id
        return entry.name_by_user or entry.name or logical_device_id

    def get_area_name(self, logical_device_id: str) -> str | None:
        """Return a logical device's Home Assistant registry area name."""
        self.get(logical_device_id)
        entry = dr.async_get(self._hass).async_get_device_by_identifier(
            (DOMAIN, logical_device_id),
            self._config_entry_id,
        )
        if entry is None or entry.area_id is None:
            return None
        area = ar.async_get(self._hass).async_get_area(entry.area_id)
        return area.name if area is not None else None

    def get_details(self, logical_device_id: str) -> LogicalDeviceDetails:
        """Return descriptive metadata from Home Assistant's device registry."""
        self.get(logical_device_id)
        entry = dr.async_get(self._hass).async_get_device_by_identifier(
            (DOMAIN, logical_device_id),
            self._config_entry_id,
        )
        if entry is None:
            return LogicalDeviceDetails(manufacturer=MANUFACTURER, model=MODEL)
        return LogicalDeviceDetails(
            manufacturer=entry.manufacturer or MANUFACTURER,
            model=entry.model or MODEL,
            model_id=entry.model_id,
            hardware_version=entry.hw_version,
            software_version=entry.sw_version,
            serial_number=entry.serial_number,
        )

    def update_details(
        self,
        logical_device_id: str,
        details: LogicalDeviceDetails,
    ) -> None:
        """Update descriptive metadata in Home Assistant's device registry."""
        logical_device = self.get(logical_device_id)
        registry = dr.async_get(self._hass)
        entry = self._register_device(logical_device)
        registry.async_update_device(
            entry.id,
            manufacturer=details.manufacturer or MANUFACTURER,
            model=details.model or MODEL,
            model_id=details.model_id,
            hw_version=details.hardware_version,
            sw_version=details.software_version,
            serial_number=details.serial_number,
        )

    async def async_create_proxy(  # noqa: PLR0913
        self,
        logical_device_id: str,
        *,
        platform: ProxyPlatform,
        backing_entity_id: str,
        backing_entity_registry_id: str | None,
        running_total_unit: str | None = None,
        bound: bool = True,
    ) -> ProxyDefinition:
        """Create a stable proxy definition.

        A running_total_unit makes a sensor proxy keep a running total in that unit.
        Without bound, the proxy starts disconnected.
        """
        (proxy,) = await self.async_create_proxies(
            logical_device_id,
            [
                NewProxy(
                    platform=platform,
                    backing=BackingRef(backing_entity_id, backing_entity_registry_id),
                    running_total_unit=running_total_unit,
                    bound=bound,
                )
            ],
        )
        return proxy

    async def async_create_proxies(
        self,
        logical_device_id: str,
        proxies: Sequence[NewProxy],
    ) -> tuple[ProxyDefinition, ...]:
        """Create several proxies of one logical device with a single save."""
        self.get(logical_device_id)
        created = tuple(
            self._new_proxy_definition(logical_device_id, proxy) for proxy in proxies
        )
        if created:
            self._data = replace(self._data, proxies=(*self._data.proxies, *created))
            await self._async_save()
        return created

    @staticmethod
    def _new_proxy_definition(
        logical_device_id: str, proxy: NewProxy
    ) -> ProxyDefinition:
        """Build a validated proxy definition with a fresh identity."""
        return ProxyDefinition.from_dict(
            ProxyDefinition(
                id=uuid4().hex,
                logical_device_id=logical_device_id,
                platform=proxy.platform,
                backing_entity_id=proxy.backing.entity_id,
                backing_entity_registry_id=proxy.backing.registry_id,
                bound=proxy.bound,
                running_total=proxy.running_total_unit is not None,
                running_total_unit=proxy.running_total_unit,
            ).as_dict()
        )

    async def async_rebind_proxy(
        self,
        proxy_id: str,
        *,
        backing_entity_id: str,
        backing_entity_registry_id: str | None,
    ) -> ProxyDefinition:
        """Change or connect a proxy source while preserving the proxy identity."""
        current = self.get_proxy(proxy_id)
        return await self._async_replace_proxy(
            self._connected(
                current, BackingRef(backing_entity_id, backing_entity_registry_id)
            )
        )

    async def async_unbind_proxy(self, proxy_id: str) -> ProxyDefinition:
        """Disconnect a proxy from its backing entity, keeping its identity."""
        current = self.get_proxy(proxy_id)
        if not current.bound:
            return current
        return await self._async_replace_proxy(self._disconnected(current))

    async def async_apply_bindings(
        self, bindings: Mapping[str, BackingRef | None]
    ) -> tuple[ProxyDefinition, ...]:
        """Connect, change, or disconnect several proxies with a single save.

        A backing reference connects the proxy or changes its backing entity, None
        disconnects it. Disconnecting a disconnected proxy changes nothing. Returns
        the changed definitions in the order of the given bindings.
        """
        changed: dict[str, ProxyDefinition] = {}
        for proxy_id, backing in bindings.items():
            current = self.get_proxy(proxy_id)
            if backing is not None:
                changed[proxy_id] = self._connected(current, backing)
            elif current.bound:
                changed[proxy_id] = self._disconnected(current)
        if not changed:
            return ()
        self._data = replace(
            self._data,
            proxies=tuple(changed.get(item.id, item) for item in self._data.proxies),
        )
        await self._async_save()
        return tuple(changed.values())

    @staticmethod
    def _connected(current: ProxyDefinition, backing: BackingRef) -> ProxyDefinition:
        """Return a proxy definition connected to a backing entity."""
        return ProxyDefinition.from_dict(
            replace(
                current,
                backing_entity_id=backing.entity_id,
                backing_entity_registry_id=backing.registry_id,
                bound=True,
                binding_generation=current.binding_generation + 1,
            ).as_dict()
        )

    @staticmethod
    def _disconnected(current: ProxyDefinition) -> ProxyDefinition:
        """Return a proxy definition disconnected from its backing entity."""
        return ProxyDefinition.from_dict(
            replace(
                current,
                bound=False,
                binding_generation=current.binding_generation + 1,
            ).as_dict()
        )

    async def _async_replace_proxy(self, updated: ProxyDefinition) -> ProxyDefinition:
        """Store and persist a validated, changed proxy definition."""
        self._data = replace(
            self._data,
            proxies=tuple(
                updated if item.id == updated.id else item
                for item in self._data.proxies
            ),
        )
        await self._async_save()
        return updated

    async def async_delete_proxy(self, proxy_id: str) -> None:
        """Delete a persisted and live proxy while preserving its backing entity."""
        proxy = self.get_proxy(proxy_id)
        self._data = replace(
            self._data,
            proxies=tuple(
                proxy for proxy in self._data.proxies if proxy.id != proxy_id
            ),
        )
        await self._async_save()

        entity_registry = er.async_get(self._hass)
        if entity_id := entity_registry.async_get_entity_id(
            proxy.platform, DOMAIN, proxy.id
        ):
            entity_registry.async_remove(entity_id)
        self._hass.config_entries.async_schedule_reload(self._config_entry_id)

    def get_proxy(self, proxy_id: str) -> ProxyDefinition:
        """Return a proxy definition or raise KeyError."""
        for proxy in self._data.proxies:
            if proxy.id == proxy_id:
                return proxy
        raise KeyError(proxy_id)

    def get_proxy_name(self, proxy_id: str) -> str:
        """Return a proxy's Home Assistant registry display name."""
        proxy = self.get_proxy(proxy_id)
        registry = er.async_get(self._hass)
        entity_id = registry.async_get_entity_id(proxy.platform, DOMAIN, proxy.id)
        if entity_id is None or (entry := registry.async_get(entity_id)) is None:
            return resolve_proxy_name(self._hass, proxy)
        return entry.entity_name or resolve_proxy_name(self._hass, proxy)

    async def _async_save(self) -> None:
        """Persist all definitions atomically and notify subscribers."""
        await self._store.async_save(self._data.as_dict())
        async_dispatcher_send(self._hass, SIGNAL_UPDATED)

    def _register_device(
        self,
        logical_device: LogicalDevice,
        *,
        name: str | None = None,
    ) -> dr.DeviceEntry:
        """Create or reconcile a Home Assistant device registry entry."""
        registry = dr.async_get(self._hass)
        if entry := registry.async_get_device_by_identifier(
            (DOMAIN, logical_device.id),
            self._config_entry_id,
        ):
            return entry
        return registry.async_get_or_create(
            config_entry_id=self._config_entry_id,
            identifiers={(DOMAIN, logical_device.id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=name,
        )
