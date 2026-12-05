"""WebSocket API for managing logical devices from the admin panel.

Every command is admin-only and works on the singleton config entry's manager.
Names, areas, states, and icons come from Home Assistant itself, so the commands
only deal with identities, bindings, and the proxies' backing entities.

Mutations validate everything first and change nothing when anything is invalid.
They schedule one reload of the config entry, as the options flow does, which
creates, updates, and removes the proxy entities. Subscribers hear about every
saved change and again when the reload is done.
"""

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import TYPE_CHECKING, Any, Final

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.hass_dict import HassKey

from .backing_entity import backing_registry_entry, resolve_backing_entity_id
from .backing_validation import (
    BackingValidationError,
    validate_new_proxy,
    validate_rebind,
)
from .bind_preview import preview_device_binding
from .const import DOMAIN, SIGNAL_UPDATED
from .manager import BackingRef, LogicalDeviceManager

if TYPE_CHECKING:
    from .models import LogicalDevice, ProxyDefinition

type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any]], Awaitable[None]
]

_DATA_COMMANDS_REGISTERED: HassKey[bool] = HassKey(f"{DOMAIN}_websocket_commands")

_PROXY_SPEC: Final = {
    probatio.Required("backing_entity_id"): str,
    probatio.Optional("running_total", default=False): bool,
    probatio.Optional("bound", default=True): bool,
}


class _CommandError(Exception):
    """An error to report to the client under a given code."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.code = code


def _reports_errors(func: _Handler) -> _Handler:
    """Answer the expected command failures with their error code."""

    @wraps(func)
    async def wrapper(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        try:
            await func(hass, connection, msg)
        except (_CommandError, BackingValidationError) as error:
            connection.send_error(msg["id"], error.code, str(error))

    return wrapper


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register all commands. Home Assistant has no way to remove them again."""
    if hass.data.get(_DATA_COMMANDS_REGISTERED):
        return
    hass.data[_DATA_COMMANDS_REGISTERED] = True
    for command in _COMMANDS:
        websocket_api.async_register_command(hass, command)


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "logical_devices/list"})
@websocket_api.async_response
@_reports_errors
async def _list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return all logical devices with their proxies and backing entities."""
    entry_id, manager = _get_manager(hass)
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry_id,
            "logical_devices": [
                {
                    "id": logical_device.id,
                    "device_id": manager.get_device_id(logical_device.id),
                    "proxies": [
                        _proxy_info(hass, proxy)
                        for proxy in manager.proxies
                        if proxy.logical_device_id == logical_device.id
                    ],
                }
                for logical_device in manager.logical_devices
            ],
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {probatio.Required("type"): "logical_devices/subscribe"}
)
@callback
def _subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send an update event after every change and every finished reload.

    The subscription does not need a loaded config entry: it has to survive the
    reloads that follow the changes.
    """

    @callback
    def _updated() -> None:
        connection.send_event(msg["id"], {"event": "updated"})

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATED, _updated
    )
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/device/create",
        probatio.Required("name"): probatio.All(
            str, probatio.Strip, probatio.Length(min=1)
        ),
        probatio.Optional("area_id"): probatio.Any(str, None),
        probatio.Optional("proxies"): [_PROXY_SPEC],
    }
)
@websocket_api.async_response
@_reports_errors
async def _device_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Create a logical device, optionally with its first proxies."""
    entry_id, manager = _get_manager(hass)
    area_id: str | None = msg.get("area_id")
    if area_id is not None and ar.async_get(hass).async_get_area(area_id) is None:
        raise _CommandError(websocket_api.ERR_NOT_FOUND, f"Area {area_id} not found")
    proxies = [
        validate_new_proxy(
            hass,
            spec["backing_entity_id"],
            running_total=spec["running_total"],
            bound=spec["bound"],
        )
        for spec in msg.get("proxies", [])
    ]
    logical_device = await manager.async_create(
        name=msg["name"], area_id=area_id, proxies=proxies
    )
    result = {
        "logical_device_id": logical_device.id,
        "device_id": manager.get_device_id(logical_device.id),
    }
    if proxies:
        hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], result)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/device/delete",
        probatio.Required("logical_device_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _device_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a logical device and its proxies, never their backing entities."""
    _, manager = _get_manager(hass)
    logical_device = _get_logical_device(manager, msg["logical_device_id"])
    # The manager schedules the reload when proxy entities have to go.
    await manager.async_delete(logical_device.id)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/device/bind_preview",
        probatio.Required("logical_device_id"): str,
        probatio.Required("backing_device_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _device_bind_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Suggest which entity of a backing device should back each proxy."""
    _, manager = _get_manager(hass)
    logical_device = _get_logical_device(manager, msg["logical_device_id"])
    backing_device_id: str = msg["backing_device_id"]
    if dr.async_get(hass).async_get(backing_device_id) is None:
        raise _CommandError(
            websocket_api.ERR_NOT_FOUND, f"Device {backing_device_id} not found"
        )
    previews = preview_device_binding(
        hass,
        _device_proxies(manager, logical_device),
        backing_device_id,
    )
    connection.send_result(
        msg["id"],
        {
            "mapping": [
                {
                    "proxy_id": preview.proxy_id,
                    "candidates": list(preview.candidates),
                    "suggested": preview.suggested,
                }
                for preview in previews
            ]
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/device/bind",
        probatio.Required("logical_device_id"): str,
        probatio.Required("bindings"): {str: probatio.Any(str, None)},
    }
)
@websocket_api.async_response
@_reports_errors
async def _device_bind(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Connect, change, or disconnect several proxies of a logical device.

    An entity ID connects the proxy or changes its backing entity, null
    disconnects it. Proxies that are not listed stay as they are.
    """
    entry_id, manager = _get_manager(hass)
    logical_device = _get_logical_device(manager, msg["logical_device_id"])
    proxies = {proxy.id: proxy for proxy in _device_proxies(manager, logical_device)}
    bindings: dict[str, BackingRef | None] = {}
    for proxy_id, entity_id in msg["bindings"].items():
        if proxy_id not in proxies:
            raise _CommandError(
                websocket_api.ERR_NOT_FOUND,
                f"Proxy {proxy_id} not found in the logical device",
            )
        bindings[proxy_id] = (
            None
            if entity_id is None
            else validate_rebind(hass, proxies[proxy_id], entity_id)
        )
    if await manager.async_apply_bindings(bindings):
        hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/device/unbind",
        probatio.Required("logical_device_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _device_unbind(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Disconnect all connected proxies of a logical device."""
    entry_id, manager = _get_manager(hass)
    logical_device = _get_logical_device(manager, msg["logical_device_id"])
    disconnects: dict[str, BackingRef | None] = {
        proxy.id: None
        for proxy in _device_proxies(manager, logical_device)
        if proxy.bound
    }
    if await manager.async_apply_bindings(disconnects):
        hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/proxy/create",
        probatio.Required("logical_device_id"): str,
        probatio.Required("backing_entity_id"): str,
        probatio.Optional("running_total", default=False): bool,
        probatio.Optional("bound", default=True): bool,
    }
)
@websocket_api.async_response
@_reports_errors
async def _proxy_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Create a proxy, connected to its backing entity unless told otherwise."""
    entry_id, manager = _get_manager(hass)
    logical_device = _get_logical_device(manager, msg["logical_device_id"])
    new_proxy = validate_new_proxy(
        hass,
        msg["backing_entity_id"],
        running_total=msg["running_total"],
        bound=msg["bound"],
    )
    (proxy,) = await manager.async_create_proxies(logical_device.id, [new_proxy])
    hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], {"proxy_id": proxy.id})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/proxy/rebind",
        probatio.Required("proxy_id"): str,
        probatio.Required("backing_entity_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _proxy_rebind(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Connect a proxy to a backing entity or change its backing entity."""
    entry_id, manager = _get_manager(hass)
    proxy = _get_proxy(manager, msg["proxy_id"])
    backing = validate_rebind(hass, proxy, msg["backing_entity_id"])
    await manager.async_rebind_proxy(
        proxy.id,
        backing_entity_id=backing.entity_id,
        backing_entity_registry_id=backing.registry_id,
    )
    hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/proxy/unbind",
        probatio.Required("proxy_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _proxy_unbind(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Disconnect a proxy from its backing entity."""
    entry_id, manager = _get_manager(hass)
    proxy = _get_proxy(manager, msg["proxy_id"])
    if proxy.bound:
        await manager.async_unbind_proxy(proxy.id)
        hass.config_entries.async_schedule_reload(entry_id)
    connection.send_result(msg["id"], {})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "logical_devices/proxy/delete",
        probatio.Required("proxy_id"): str,
    }
)
@websocket_api.async_response
@_reports_errors
async def _proxy_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a proxy, never its backing entity."""
    _, manager = _get_manager(hass)
    proxy = _get_proxy(manager, msg["proxy_id"])
    # The manager schedules the reload that removes the proxy entity.
    await manager.async_delete_proxy(proxy.id)
    connection.send_result(msg["id"], {})


_COMMANDS: Final = (
    _list,
    _subscribe,
    _device_create,
    _device_delete,
    _device_bind_preview,
    _device_bind,
    _device_unbind,
    _proxy_create,
    _proxy_rebind,
    _proxy_unbind,
    _proxy_delete,
)


def _get_manager(hass: HomeAssistant) -> tuple[str, LogicalDeviceManager]:
    """Return the config entry ID and manager of the set-up singleton entry."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        manager = getattr(entry, "runtime_data", None)
        if isinstance(manager, LogicalDeviceManager):
            return entry.entry_id, manager
    raise _CommandError(websocket_api.ERR_NOT_FOUND, "Logical Devices is not set up")


def _get_logical_device(
    manager: LogicalDeviceManager, logical_device_id: str
) -> LogicalDevice:
    """Return a logical device or fail with not_found."""
    try:
        return manager.get(logical_device_id)
    except KeyError as error:
        raise _CommandError(
            websocket_api.ERR_NOT_FOUND,
            f"Logical device {logical_device_id} not found",
        ) from error


def _get_proxy(manager: LogicalDeviceManager, proxy_id: str) -> ProxyDefinition:
    """Return a proxy definition or fail with not_found."""
    try:
        return manager.get_proxy(proxy_id)
    except KeyError as error:
        raise _CommandError(
            websocket_api.ERR_NOT_FOUND, f"Proxy {proxy_id} not found"
        ) from error


def _device_proxies(
    manager: LogicalDeviceManager, logical_device: LogicalDevice
) -> list[ProxyDefinition]:
    """Return the proxies of a logical device in storage order."""
    return [
        proxy
        for proxy in manager.proxies
        if proxy.logical_device_id == logical_device.id
    ]


def _proxy_info(hass: HomeAssistant, proxy: ProxyDefinition) -> dict[str, Any]:
    """Describe a proxy with its entity and the backing entity it currently has."""
    backing = backing_registry_entry(hass, proxy)
    return {
        "id": proxy.id,
        "platform": proxy.platform,
        "entity_id": er.async_get(hass).async_get_entity_id(
            proxy.platform, DOMAIN, proxy.id
        ),
        "bound": proxy.bound,
        "binding_generation": proxy.binding_generation,
        "backing_entity_id": proxy.backing_entity_id,
        "backing_entity_registry_id": proxy.backing_entity_registry_id,
        "resolved_backing_entity_id": (
            resolve_backing_entity_id(
                hass,
                entity_registry_id=proxy.backing_entity_registry_id,
                fallback_entity_id=proxy.backing_entity_id,
            )
            if proxy.bound
            else None
        ),
        "backing_device_id": backing.device_id if backing is not None else None,
        "running_total": proxy.running_total,
        "running_total_unit": proxy.running_total_unit,
    }
