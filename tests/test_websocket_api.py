"""Tests for the Logical Devices WebSocket API used by the admin panel."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import (
    DATA_DISPATCHER,
    async_dispatcher_connect,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN, SIGNAL_UPDATED

from .plugs import Plug, add_plug, set_plug

if TYPE_CHECKING:
    from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

# The entity IDs of the first plug, which parametrized cases cannot take from it.
RELAY_A = "switch.a_relay_0"
POWER_A = "sensor.a_energy_power"

ALL_COMMANDS: list[tuple[str, dict[str, Any]]] = [
    ("list", {}),
    ("subscribe", {}),
    ("device/create", {"name": "Stern"}),
    ("device/delete", {"logical_device_id": "any"}),
    (
        "device/bind_preview",
        {"logical_device_id": "any", "backing_device_id": "any"},
    ),
    ("device/bind", {"logical_device_id": "any", "bindings": {}}),
    ("device/unbind", {"logical_device_id": "any"}),
    (
        "proxy/create",
        {"logical_device_id": "any", "backing_entity_id": "switch.any"},
    ),
    ("proxy/rebind", {"proxy_id": "any", "backing_entity_id": "switch.any"}),
    ("proxy/unbind", {"proxy_id": "any"}),
    ("proxy/delete", {"proxy_id": "any"}),
]


@dataclass(frozen=True)
class Role:
    """A logical device with a switch, a power, and an energy proxy."""

    logical_device_id: str
    device_id: str
    switch: str
    power: str
    energy: str


async def _send(
    client: MockHAClientWebSocket, command: str, **payload: Any
) -> dict[str, Any]:
    """Send a command and return its result message."""
    await client.send_json_auto_id({"type": f"logical_devices/{command}", **payload})
    return dict(await client.receive_json())


async def _call(client: MockHAClientWebSocket, command: str, **payload: Any) -> Any:
    """Send a command that must succeed and return its result."""
    message = await _send(client, command, **payload)
    assert message["success"], message
    return message["result"]


async def _error(client: MockHAClientWebSocket, command: str, **payload: Any) -> str:
    """Send a command that must fail and return its error code."""
    message = await _send(client, command, **payload)
    assert not message["success"], message
    return str(message["error"]["code"])


async def _devices(client: MockHAClientWebSocket) -> dict[str, dict[str, Any]]:
    """Return the listed logical devices by ID, with their proxies by ID."""
    result = await _call(client, "list")
    return {
        device["id"]: {**device, "proxies": {p["id"]: p for p in device["proxies"]}}
        for device in result["logical_devices"]
    }


async def _create_role(
    hass: HomeAssistant, client: MockHAClientWebSocket, plug: Plug, name: str = "Stern"
) -> Role:
    """Create a logical device that follows a plug and wait for its entities."""
    created = await _call(
        client,
        "device/create",
        name=name,
        proxies=[
            {"backing_entity_id": plug.relay},
            {"backing_entity_id": plug.power},
            {"backing_entity_id": plug.energy_total, "running_total": True},
        ],
    )
    await hass.async_block_till_done()
    device = (await _devices(client))[created["logical_device_id"]]
    proxies = list(device["proxies"].values())
    return Role(
        logical_device_id=created["logical_device_id"],
        device_id=created["device_id"],
        switch=next(p["id"] for p in proxies if p["platform"] == "switch"),
        power=next(
            p["id"]
            for p in proxies
            if p["platform"] == "sensor" and not p["running_total"]
        ),
        energy=next(p["id"] for p in proxies if p["running_total"]),
    )


def _owned_registry_entries(
    hass: HomeAssistant, entry: MockConfigEntry
) -> tuple[list[dr.DeviceEntry], list[er.RegistryEntry]]:
    """Return the devices and entities that the config entry owns."""
    return (
        dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id),
        er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id),
    )


def _registry_id(hass: HomeAssistant, entity_id: str) -> str:
    """Return the entity registry ID of an entity."""
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    return entry.id


def _state(hass: HomeAssistant, entity_id: str | None) -> str:
    """Return a live entity's state."""
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


@pytest.fixture
async def client(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    logical_devices_entry: MockConfigEntry,
) -> MockHAClientWebSocket:
    """Return an admin WebSocket client with Logical Devices set up."""
    return await hass_ws_client(hass)


@pytest.fixture
async def read_only_client(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
    logical_devices_entry: MockConfigEntry,
) -> MockHAClientWebSocket:
    """Return a WebSocket client of a user who is not an administrator."""
    return await hass_ws_client(hass, hass_read_only_access_token)


@pytest.fixture
def plug_a(hass: HomeAssistant) -> Plug:
    """Return the first smart plug."""
    plug = add_plug(hass, "A4CF12AABB01", "a")
    assert (plug.relay, plug.power) == (RELAY_A, POWER_A)
    return plug


@pytest.fixture
def plug_b(hass: HomeAssistant) -> Plug:
    """Return the second smart plug."""
    return add_plug(hass, "A4CF12AABB02", "b")


@pytest.fixture
async def role(
    hass: HomeAssistant, client: MockHAClientWebSocket, plug_a: Plug
) -> Role:
    """Return a logical device that follows the first plug."""
    return await _create_role(hass, client, plug_a)


async def test_list_is_empty_without_logical_devices(
    client: MockHAClientWebSocket, logical_devices_entry: MockConfigEntry
) -> None:
    """The panel starts from an empty list and learns the config entry."""
    assert await _call(client, "list") == {
        "entry_id": logical_devices_entry.entry_id,
        "logical_devices": [],
    }


async def test_list_describes_proxies_and_their_backing_entities(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
    plug_b: Plug,
) -> None:
    """Each proxy reports its entity, binding, and the backing entity it resolves."""
    role = await _create_role(hass, client, plug_a)
    entities = er.async_get(hass)
    device = (await _devices(client))[role.logical_device_id]
    assert device["device_id"] == role.device_id
    switch, power, energy = (
        device["proxies"][proxy_id]
        for proxy_id in (role.switch, role.power, role.energy)
    )

    assert switch == {
        "id": role.switch,
        "platform": "switch",
        "entity_id": entities.async_get_entity_id("switch", DOMAIN, role.switch),
        "bound": True,
        "binding_generation": 0,
        "backing_entity_id": plug_a.relay,
        "backing_entity_registry_id": _registry_id(hass, plug_a.relay),
        "resolved_backing_entity_id": plug_a.relay,
        "backing_device_id": plug_a.device_id,
        "running_total": False,
        "running_total_unit": None,
    }
    assert switch["entity_id"] is not None
    assert power["running_total"] is False
    assert energy["running_total"] is True
    assert energy["running_total_unit"] == "kWh"
    assert energy["backing_device_id"] == plug_a.device_id

    # Renaming the backing entity is followed through its registry identity.
    entities.async_update_entity(plug_a.relay, new_entity_id="switch.renamed_relay")
    await hass.async_block_till_done()
    renamed = (await _devices(client))[role.logical_device_id]["proxies"][role.switch]
    assert renamed["backing_entity_id"] == plug_a.relay
    assert renamed["resolved_backing_entity_id"] == "switch.renamed_relay"

    # A disconnected proxy resolves nothing but still names its last device.
    await _call(client, "proxy/unbind", proxy_id=role.switch)
    await hass.async_block_till_done()
    unbound = (await _devices(client))[role.logical_device_id]["proxies"][role.switch]
    assert unbound["bound"] is False
    assert unbound["binding_generation"] == 1
    assert unbound["resolved_backing_entity_id"] is None
    assert unbound["backing_device_id"] == plug_a.device_id

    # A backing entity that no longer exists resolves to nothing.
    await _call(
        client, "proxy/rebind", proxy_id=role.power, backing_entity_id=plug_b.power
    )
    await hass.async_block_till_done()
    entities.async_remove(plug_b.power)
    gone = (await _devices(client))[role.logical_device_id]["proxies"][role.power]
    assert gone["bound"] is True
    assert gone["resolved_backing_entity_id"] is None
    assert gone["backing_device_id"] is None


async def test_create_device_with_bound_unbound_and_running_total_proxies(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
) -> None:
    """One command creates a named device in an area with all its proxies."""
    area = ar.async_get(hass).async_create("Garten")
    entities = er.async_get(hass)

    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        created = await _call(
            client,
            "device/create",
            name="  Herrnhuter Stern ",
            area_id=area.id,
            proxies=[
                {"backing_entity_id": plug_a.relay},
                {"backing_entity_id": plug_a.power, "bound": False},
                {"backing_entity_id": plug_a.energy_total, "running_total": True},
                {
                    "backing_entity_id": plug_a.energy_today,
                    "running_total": True,
                    "bound": False,
                },
            ],
        )
        await hass.async_block_till_done()

    schedule_reload.assert_called_once_with(logical_devices_entry.entry_id)
    device = dr.async_get(hass).async_get(created["device_id"])
    assert device is not None
    assert device.identifiers == {(DOMAIN, created["logical_device_id"])}
    assert device.name_by_user == "Herrnhuter Stern"
    assert device.area_id == area.id

    listed = (await _devices(client))[created["logical_device_id"]]
    assert listed["device_id"] == created["device_id"]
    by_backing = {
        proxy["backing_entity_id"]: proxy for proxy in listed["proxies"].values()
    }
    relay, power, energy, today = (
        by_backing[entity_id]
        for entity_id in (
            plug_a.relay,
            plug_a.power,
            plug_a.energy_total,
            plug_a.energy_today,
        )
    )
    assert (relay["bound"], relay["resolved_backing_entity_id"]) == (True, plug_a.relay)
    assert (power["bound"], power["resolved_backing_entity_id"]) == (False, None)
    assert (energy["bound"], energy["running_total_unit"]) == (True, "kWh")
    assert (today["bound"], today["running_total_unit"]) == (False, "kWh")
    assert all(proxy["binding_generation"] == 0 for proxy in listed["proxies"].values())
    for proxy in listed["proxies"].values():
        registered = entities.async_get(proxy["entity_id"])
        assert registered is not None
        assert registered.device_id == created["device_id"]

    assert _state(hass, relay["entity_id"]) == STATE_OFF
    assert _state(hass, power["entity_id"]) == STATE_UNAVAILABLE
    assert float(_state(hass, energy["entity_id"])) == pytest.approx(0)
    assert _state(hass, today["entity_id"]) == STATE_UNAVAILABLE

    # Without proxies there is nothing to reload.
    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        empty = await _call(client, "device/create", name="Leer")
    schedule_reload.assert_not_called()
    assert empty["logical_device_id"] in await _devices(client)
    assert (await _devices(client))[empty["logical_device_id"]]["proxies"] == {}
    empty_device = dr.async_get(hass).async_get(empty["device_id"])
    assert empty_device is not None
    assert empty_device.name_by_user == "Leer"
    assert empty_device.area_id is None


@pytest.mark.parametrize(
    ("invalid_spec", "code"),
    [
        ({"backing_entity_id": "sensor.missing"}, "invalid_backing_entity"),
        ({"backing_entity_id": "lock.front_door"}, "invalid_backing_entity"),
        ({"backing_entity_id": "not an entity"}, "invalid_backing_entity"),
        (
            {"backing_entity_id": POWER_A, "running_total": True},
            "invalid_running_total_backing",
        ),
        (
            {"backing_entity_id": RELAY_A, "running_total": True},
            "invalid_running_total_backing",
        ),
    ],
)
async def test_create_device_changes_nothing_when_a_proxy_is_invalid(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
    invalid_spec: dict[str, Any],
    code: str,
) -> None:
    """A batch with one invalid proxy is rejected as a whole."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    hass.states.async_set("lock.front_door", "locked")

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        error = await _error(
            client,
            "device/create",
            name="Stern",
            proxies=[{"backing_entity_id": plug_a.relay}, invalid_spec],
        )
    await hass.async_block_till_done()

    assert error == code
    schedule_reload.assert_not_called()
    assert entry.runtime_data.logical_devices == ()
    assert entry.runtime_data.proxies == ()
    assert (await _call(client, "list"))["logical_devices"] == []
    assert _owned_registry_entries(hass, entry) == ([], [])


@pytest.mark.parametrize(
    ("request_", "code"),
    [
        (
            (
                "proxy/create",
                {"logical_device_id": "unknown", "backing_entity_id": RELAY_A},
            ),
            "not_found",
        ),
        (
            (
                "proxy/create",
                {
                    "logical_device_id": "<device>",
                    "backing_entity_id": "sensor.missing",
                },
            ),
            "invalid_backing_entity",
        ),
        (
            (
                "proxy/create",
                {
                    "logical_device_id": "<device>",
                    "backing_entity_id": RELAY_A,
                    "running_total": True,
                },
            ),
            "invalid_running_total_backing",
        ),
        (
            ("proxy/rebind", {"proxy_id": "unknown", "backing_entity_id": RELAY_A}),
            "not_found",
        ),
        (
            ("proxy/rebind", {"proxy_id": "<switch>", "backing_entity_id": POWER_A}),
            "invalid_backing_entity",
        ),
        (
            (
                "proxy/rebind",
                {"proxy_id": "<switch>", "backing_entity_id": "switch.missing"},
            ),
            "invalid_backing_entity",
        ),
        (("proxy/unbind", {"proxy_id": "unknown"}), "not_found"),
        (("proxy/delete", {"proxy_id": "unknown"}), "not_found"),
        (("device/delete", {"logical_device_id": "unknown"}), "not_found"),
    ],
)
async def test_proxy_commands_report_errors_without_changing_anything(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    role: Role,
    request_: tuple[str, dict[str, Any]],
    code: str,
) -> None:
    """Unknown IDs and unsuitable backing entities are rejected."""
    before = await _devices(client)
    command, template = request_
    placeholders = {"<device>": role.logical_device_id, "<switch>": role.switch}
    payload = {key: placeholders.get(value, value) for key, value in template.items()}

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        assert await _error(client, command, **payload) == code
    await hass.async_block_till_done()

    schedule_reload.assert_not_called()
    assert await _devices(client) == before


async def test_create_device_rejects_a_blank_name_and_an_unknown_area(
    client: MockHAClientWebSocket,
) -> None:
    """The device's name and area are validated before anything is created."""
    assert await _error(client, "device/create", name="   ") == "invalid_format"
    assert (
        await _error(client, "device/create", name="Stern", area_id="nowhere")
        == "not_found"
    )
    assert (await _call(client, "list"))["logical_devices"] == []


async def test_bind_preview_suggests_the_matching_entities_of_another_plug(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
    plug_b: Plug,
) -> None:
    """A role moves to another Tasmota plug by matching entity roles."""
    role = await _create_role(hass, client, plug_a)

    preview = await _call(
        client,
        "device/bind_preview",
        logical_device_id=role.logical_device_id,
        backing_device_id=plug_b.device_id,
    )

    mapping = {item["proxy_id"]: item for item in preview["mapping"]}
    assert [item["proxy_id"] for item in preview["mapping"]] == [
        proxy["id"]
        for proxy in (await _devices(client))[role.logical_device_id][
            "proxies"
        ].values()
    ]
    assert mapping[role.switch] == {
        "proxy_id": role.switch,
        "candidates": [plug_b.relay],
        "suggested": plug_b.relay,
    }
    assert mapping[role.power]["candidates"] == [
        plug_b.power,
        plug_b.energy_today,
        plug_b.energy_total,
        plug_b.voltage,
    ]
    assert mapping[role.power]["suggested"] == plug_b.power
    # A running total can only continue from cumulative sensors.
    assert mapping[role.energy]["candidates"] == [
        plug_b.energy_today,
        plug_b.energy_total,
    ]
    assert mapping[role.energy]["suggested"] == plug_b.energy_total


@pytest.mark.parametrize("relay_name", [None, ""])
async def test_bind_preview_tells_relays_apart_by_their_unique_id(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    relay_name: str | None,
) -> None:
    """Unnamed relays are matched by the unique ID part after the shared prefix."""
    add_plug(hass, "A4CF12AABB01", "a", relay_name=relay_name, relays=2)
    other = add_plug(hass, "A4CF12AABB02", "b", relay_name=relay_name, relays=2)
    created = await _call(
        client,
        "device/create",
        name="Zweites Relais",
        proxies=[{"backing_entity_id": "switch.a_relay_1"}],
    )
    await hass.async_block_till_done()
    (proxy_id,) = (await _devices(client))[created["logical_device_id"]]["proxies"]

    preview = await _call(
        client,
        "device/bind_preview",
        logical_device_id=created["logical_device_id"],
        backing_device_id=other.device_id,
    )

    assert preview["mapping"] == [
        {
            "proxy_id": proxy_id,
            "candidates": ["switch.b_relay_0", "switch.b_relay_1"],
            "suggested": "switch.b_relay_1",
        }
    ]


async def test_bind_preview_reports_unknown_logical_devices_and_backing_devices(
    hass: HomeAssistant, client: MockHAClientWebSocket, plug_a: Plug
) -> None:
    """Both IDs of the preview have to exist."""
    role = await _create_role(hass, client, plug_a)
    assert (
        await _error(
            client,
            "device/bind_preview",
            logical_device_id="unknown",
            backing_device_id=plug_a.device_id,
        )
        == "not_found"
    )
    assert (
        await _error(
            client,
            "device/bind_preview",
            logical_device_id=role.logical_device_id,
            backing_device_id="unknown",
        )
        == "not_found"
    )


async def test_bind_mixes_rebinding_and_disconnecting_with_one_reload(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
    plug_b: Plug,
) -> None:
    """Some proxies follow another plug, some disconnect, the rest stay."""
    role = await _create_role(hass, client, plug_a)
    before = (await _devices(client))[role.logical_device_id]["proxies"]
    set_plug(hass, plug_a, power=10.0, energy=101.5)
    set_plug(hass, plug_b, power=20.0, energy=500.0)
    hass.states.async_set(plug_b.relay, STATE_ON)
    await hass.async_block_till_done()
    assert float(_state(hass, before[role.energy]["entity_id"])) == pytest.approx(1.5)

    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        assert (
            await _call(
                client,
                "device/bind",
                logical_device_id=role.logical_device_id,
                bindings={
                    role.switch: plug_b.relay,
                    role.power: None,
                    role.energy: plug_b.energy_total,
                },
            )
            == {}
        )
        await hass.async_block_till_done()

    schedule_reload.assert_called_once_with(logical_devices_entry.entry_id)
    after = (await _devices(client))[role.logical_device_id]["proxies"]
    switch, power, energy = (after[p] for p in (role.switch, role.power, role.energy))
    assert (switch["bound"], switch["binding_generation"]) == (True, 1)
    assert switch["resolved_backing_entity_id"] == plug_b.relay
    assert switch["backing_device_id"] == plug_b.device_id
    assert (power["bound"], power["binding_generation"]) == (False, 1)
    assert power["resolved_backing_entity_id"] is None
    assert (energy["bound"], energy["binding_generation"]) == (True, 1)
    assert energy["resolved_backing_entity_id"] == plug_b.energy_total
    for proxy_id in (role.switch, role.power, role.energy):
        assert after[proxy_id]["entity_id"] == before[proxy_id]["entity_id"]

    assert _state(hass, switch["entity_id"]) == STATE_ON
    assert _state(hass, power["entity_id"]) == STATE_UNAVAILABLE
    # The running total continues from its 1.5 kWh without a jump.
    assert float(_state(hass, energy["entity_id"])) == pytest.approx(1.5)
    set_plug(hass, plug_b, power=20.0, energy=502.0)
    await hass.async_block_till_done()
    assert float(_state(hass, energy["entity_id"])) == pytest.approx(3.5)

    # Connecting a disconnected proxy again works the same way.
    await _call(
        client,
        "device/bind",
        logical_device_id=role.logical_device_id,
        bindings={role.power: plug_b.power},
    )
    await hass.async_block_till_done()
    reconnected = (await _devices(client))[role.logical_device_id]["proxies"]
    assert reconnected[role.power]["bound"] is True
    assert reconnected[role.power]["binding_generation"] == (
        power["binding_generation"] + 1
    )
    assert _state(hass, reconnected[role.power]["entity_id"]) == "20.0"
    assert reconnected[role.switch]["binding_generation"] == 1


async def test_bind_changes_nothing_when_a_binding_is_invalid(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
    plug_b: Plug,
) -> None:
    """A batch with one invalid binding is rejected as a whole."""
    role = await _create_role(hass, client, plug_a)
    other = await _create_role(hass, client, plug_a, name="Anderes")
    before = await _devices(client)
    cases = [
        (
            {role.switch: plug_b.relay, role.power: "sensor.missing"},
            "invalid_backing_entity",
        ),
        (
            {role.switch: plug_b.relay, role.power: plug_b.relay},
            "invalid_backing_entity",
        ),
        (
            {role.switch: plug_b.relay, role.energy: plug_b.power},
            "invalid_running_total_backing",
        ),
        ({role.switch: plug_b.relay, "unknown": plug_b.power}, "not_found"),
        (
            {role.switch: plug_b.relay, other.power: plug_b.power},
            "not_found",
        ),
    ]

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        for bindings, code in cases:
            assert (
                await _error(
                    client,
                    "device/bind",
                    logical_device_id=role.logical_device_id,
                    bindings=bindings,
                )
                == code
            )
        assert (
            await _error(
                client,
                "device/bind",
                logical_device_id="unknown",
                bindings={},
            )
            == "not_found"
        )
    await hass.async_block_till_done()

    schedule_reload.assert_not_called()
    assert await _devices(client) == before


async def test_bind_that_changes_nothing_does_not_reload(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
) -> None:
    """Disconnecting what is disconnected and an empty batch are no changes."""
    role = await _create_role(hass, client, plug_a)
    await _call(client, "proxy/unbind", proxy_id=role.power)
    await hass.async_block_till_done()
    before = await _devices(client)

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        await _call(
            client,
            "device/bind",
            logical_device_id=role.logical_device_id,
            bindings={role.power: None},
        )
        await _call(
            client, "device/bind", logical_device_id=role.logical_device_id, bindings={}
        )

    schedule_reload.assert_not_called()
    assert await _devices(client) == before


async def test_device_unbind_disconnects_every_connected_proxy(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
) -> None:
    """A role is disconnected from its plug in one go, at the end of the season."""
    role = await _create_role(hass, client, plug_a)
    other = await _create_role(hass, client, plug_a, name="Anderes")
    await _call(client, "proxy/unbind", proxy_id=role.power)
    await hass.async_block_till_done()

    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        assert (
            await _call(
                client, "device/unbind", logical_device_id=role.logical_device_id
            )
            == {}
        )
        await hass.async_block_till_done()

    schedule_reload.assert_called_once_with(logical_devices_entry.entry_id)
    devices = await _devices(client)
    proxies = devices[role.logical_device_id]["proxies"]
    assert [proxy["bound"] for proxy in proxies.values()] == [False] * 3
    # The proxy that was disconnected before keeps its generation.
    assert proxies[role.switch]["binding_generation"] == 1
    assert proxies[role.power]["binding_generation"] == 1
    assert proxies[role.energy]["binding_generation"] == 1
    assert all(
        _state(hass, proxy["entity_id"]) == STATE_UNAVAILABLE
        for proxy in proxies.values()
    )
    # The other logical device on the same plug is not touched.
    assert all(
        proxy["bound"] for proxy in devices[other.logical_device_id]["proxies"].values()
    )

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        await _call(client, "device/unbind", logical_device_id=role.logical_device_id)
    schedule_reload.assert_not_called()
    assert (
        await _error(client, "device/unbind", logical_device_id="unknown")
        == "not_found"
    )


async def test_proxy_lifecycle_create_rebind_unbind_and_delete(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
    plug_b: Plug,
) -> None:
    """Single proxies are created, moved, disconnected, and deleted at runtime."""
    created = await _call(client, "device/create", name="Stern")
    logical_device_id = created["logical_device_id"]
    entities = er.async_get(hass)

    async def proxies() -> Any:
        await hass.async_block_till_done()
        return (await _devices(client))[logical_device_id]["proxies"]

    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        result = await _call(
            client,
            "proxy/create",
            logical_device_id=logical_device_id,
            backing_entity_id=plug_a.relay,
        )
        switch_id = result["proxy_id"]
        listed = await proxies()
        assert schedule_reload.call_count == 1
        assert listed[switch_id]["bound"] is True
        assert _state(hass, listed[switch_id]["entity_id"]) == STATE_OFF

        energy_id = (
            await _call(
                client,
                "proxy/create",
                logical_device_id=logical_device_id,
                backing_entity_id=plug_a.energy_total,
                running_total=True,
                bound=False,
            )
        )["proxy_id"]
        listed = await proxies()
        assert schedule_reload.call_count == 2  # noqa: PLR2004
        assert listed[energy_id]["bound"] is False
        assert listed[energy_id]["running_total_unit"] == "kWh"
        assert listed[energy_id]["backing_device_id"] == plug_a.device_id
        assert _state(hass, listed[energy_id]["entity_id"]) == STATE_UNAVAILABLE

        # Connecting a disconnected proxy and moving a connected one are rebinding.
        assert (
            await _call(
                client,
                "proxy/rebind",
                proxy_id=energy_id,
                backing_entity_id=plug_b.energy_total,
            )
            == {}
        )
        assert (
            await _call(
                client,
                "proxy/rebind",
                proxy_id=switch_id,
                backing_entity_id=plug_b.relay,
            )
            == {}
        )
        listed = await proxies()
        assert schedule_reload.call_count == 4  # noqa: PLR2004
        assert listed[energy_id]["bound"] is True
        assert listed[energy_id]["binding_generation"] == 1
        assert listed[energy_id]["resolved_backing_entity_id"] == plug_b.energy_total
        assert listed[switch_id]["resolved_backing_entity_id"] == plug_b.relay
        assert listed[switch_id]["binding_generation"] == 1

        assert await _call(client, "proxy/unbind", proxy_id=switch_id) == {}
        listed = await proxies()
        assert schedule_reload.call_count == 5  # noqa: PLR2004
        assert listed[switch_id]["bound"] is False
        assert listed[switch_id]["binding_generation"] == 2  # noqa: PLR2004
        assert _state(hass, listed[switch_id]["entity_id"]) == STATE_UNAVAILABLE

        # Disconnecting a disconnected proxy is no change.
        assert await _call(client, "proxy/unbind", proxy_id=switch_id) == {}
        assert schedule_reload.call_count == 5  # noqa: PLR2004

        switch_entity_id = listed[switch_id]["entity_id"]
        assert await _call(client, "proxy/delete", proxy_id=switch_id) == {}
        listed = await proxies()
        assert schedule_reload.call_count == 6  # noqa: PLR2004

    assert switch_id not in listed
    assert energy_id in listed
    assert entities.async_get(switch_entity_id) is None
    assert hass.states.get(switch_entity_id) is None
    # Backing entities and their device are never touched.
    for backing in (plug_a.relay, plug_b.relay, plug_b.energy_total):
        assert entities.async_get(backing) is not None
    assert dr.async_get(hass).async_get(plug_a.device_id) is not None


async def test_rebind_keeps_the_platform_of_the_proxy(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
) -> None:
    """A proxy cannot move to an entity of another platform."""
    role = await _create_role(hass, client, plug_a)
    assert (
        await _error(
            client,
            "proxy/rebind",
            proxy_id=role.switch,
            backing_entity_id=plug_a.power,
        )
        == "invalid_backing_entity"
    )
    assert (
        await _error(
            client,
            "proxy/rebind",
            proxy_id=role.energy,
            backing_entity_id=plug_a.power,
        )
        == "invalid_running_total_backing"
    )


async def test_a_proxy_cannot_back_another_proxy(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    plug_a: Plug,
) -> None:
    """Proxy-to-proxy mappings are rejected."""
    role = await _create_role(hass, client, plug_a)
    proxy_entity_id = (await _devices(client))[role.logical_device_id]["proxies"][
        role.switch
    ]["entity_id"]

    assert (
        await _error(
            client,
            "proxy/create",
            logical_device_id=role.logical_device_id,
            backing_entity_id=proxy_entity_id,
        )
        == "invalid_backing_entity"
    )
    assert (
        await _error(
            client,
            "device/bind",
            logical_device_id=role.logical_device_id,
            bindings={role.switch: proxy_entity_id},
        )
        == "invalid_backing_entity"
    )


async def test_device_delete_removes_proxies_and_keeps_backing_entities(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
) -> None:
    """Deleting a logical device removes what it owns and nothing else."""
    role = await _create_role(hass, client, plug_a)
    other = await _create_role(hass, client, plug_a, name="Anderes")
    entities = er.async_get(hass)
    devices = await _devices(client)
    proxy_entity_ids = [
        proxy["entity_id"]
        for proxy in devices[role.logical_device_id]["proxies"].values()
    ]
    assert all(entities.async_get(entity_id) for entity_id in proxy_entity_ids)

    with patch.object(
        hass.config_entries,
        "async_schedule_reload",
        wraps=hass.config_entries.async_schedule_reload,
    ) as schedule_reload:
        assert (
            await _call(
                client, "device/delete", logical_device_id=role.logical_device_id
            )
            == {}
        )
        await hass.async_block_till_done()

    schedule_reload.assert_called_once_with(logical_devices_entry.entry_id)
    remaining = await _devices(client)
    assert list(remaining) == [other.logical_device_id]
    assert dr.async_get(hass).async_get(role.device_id) is None
    for entity_id in proxy_entity_ids:
        assert entities.async_get(entity_id) is None
        assert hass.states.get(entity_id) is None
    for backing in (plug_a.relay, plug_a.power, plug_a.energy_total):
        assert entities.async_get(backing) is not None
        assert hass.states.get(backing) is not None
    assert dr.async_get(hass).async_get(plug_a.device_id) is not None
    assert all(
        _state(hass, proxy["entity_id"]) != STATE_UNAVAILABLE
        for proxy in remaining[other.logical_device_id]["proxies"].values()
    )

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        empty = await _call(client, "device/create", name="Leer")
        await _call(
            client, "device/delete", logical_device_id=empty["logical_device_id"]
        )
    schedule_reload.assert_not_called()


async def test_subscribe_notifies_after_a_change_and_after_the_reload(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    plug_a: Plug,
) -> None:
    """The panel hears about a saved change and again when the reload is done."""
    await client.send_json_auto_id({"type": "logical_devices/subscribe"})
    subscribed = await client.receive_json()
    assert subscribed["success"]
    updated = {"id": subscribed["id"], "type": "event", "event": {"event": "updated"}}
    proxy_entities: list[int] = []

    @callback
    def record() -> None:
        proxy_entities.append(
            len(
                er.async_entries_for_config_entry(
                    er.async_get(hass), logical_devices_entry.entry_id
                )
            )
        )

    async_dispatcher_connect(hass, SIGNAL_UPDATED, record)

    await client.send_json_auto_id(
        {
            "type": "logical_devices/device/create",
            "name": "Stern",
            "proxies": [{"backing_entity_id": plug_a.relay}],
        }
    )
    messages = [await client.receive_json() for _ in range(3)]
    await hass.async_block_till_done()

    # The save is announced first, the finished reload last. Which of them reaches
    # the client before the result depends on how long the reload takes.
    assert messages[0] == updated
    assert sorted(message["type"] for message in messages) == [
        "event",
        "event",
        "result",
    ]
    assert [message for message in messages if message["type"] == "event"] == [
        updated,
        updated,
    ]
    # The second signal comes after the reload, when the proxy entity exists.
    assert proxy_entities == [0, 1]
    (device,) = (await _devices(client)).values()
    (proxy,) = device["proxies"].values()
    assert proxy["entity_id"] is not None


async def test_subscribe_notifies_about_changes_that_need_no_reload(
    client: MockHAClientWebSocket,
) -> None:
    """A change without proxy entities is announced once, with its save."""
    await client.send_json_auto_id({"type": "logical_devices/subscribe"})
    subscription_id = (await client.receive_json())["id"]
    updated = {"id": subscription_id, "type": "event", "event": {"event": "updated"}}

    await client.send_json_auto_id(
        {"type": "logical_devices/device/create", "name": "Leer"}
    )
    assert await client.receive_json() == updated
    created = await client.receive_json()
    assert created["success"]

    await client.send_json_auto_id(
        {
            "type": "logical_devices/device/delete",
            "logical_device_id": created["result"]["logical_device_id"],
        }
    )
    assert await client.receive_json() == updated
    assert (await client.receive_json())["result"] == {}


async def test_unsubscribing_and_closing_remove_the_listener(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
) -> None:
    """A finished subscription no longer listens for updates."""
    await client.send_json_auto_id({"type": "logical_devices/subscribe"})
    subscription_id = (await client.receive_json())["id"]
    assert len(hass.data[DATA_DISPATCHER][SIGNAL_UPDATED]) == 1

    await client.send_json_auto_id(
        {"type": "unsubscribe_events", "subscription": subscription_id}
    )
    assert (await client.receive_json())["success"]
    assert SIGNAL_UPDATED not in hass.data[DATA_DISPATCHER]

    await client.send_json_auto_id({"type": "logical_devices/subscribe"})
    assert (await client.receive_json())["success"]
    assert len(hass.data[DATA_DISPATCHER][SIGNAL_UPDATED]) == 1
    await client.close()
    await hass.async_block_till_done()
    assert SIGNAL_UPDATED not in hass.data[DATA_DISPATCHER]


async def test_subscribing_does_not_need_a_loaded_entry(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    logical_devices_entry: MockConfigEntry,
) -> None:
    """Subscribing works while the entry is unloaded and hears its next setup."""
    client = await hass_ws_client(hass)
    assert await hass.config_entries.async_unload(logical_devices_entry.entry_id)
    await hass.async_block_till_done()

    await client.send_json_auto_id({"type": "logical_devices/subscribe"})
    assert (await client.receive_json())["success"]
    assert await hass.config_entries.async_setup(logical_devices_entry.entry_id)
    await hass.async_block_till_done()

    assert (await client.receive_json())["event"] == {"event": "updated"}


@pytest.mark.parametrize(("command", "payload"), ALL_COMMANDS)
async def test_commands_require_an_admin(
    hass: HomeAssistant,
    read_only_client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    command: str,
    payload: dict[str, Any],
) -> None:
    """No command is available to a user who is not an administrator."""
    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        assert await _error(read_only_client, command, **payload) == "unauthorized"

    schedule_reload.assert_not_called()
    assert logical_devices_entry.runtime_data.logical_devices == ()
    assert SIGNAL_UPDATED not in hass.data.get(DATA_DISPATCHER, {})


@pytest.mark.parametrize(("command", "payload"), ALL_COMMANDS)
async def test_commands_report_a_missing_manager_as_not_found(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    logical_devices_entry: MockConfigEntry,
    command: str,
    payload: dict[str, Any],
) -> None:
    """Without a set-up config entry there is no manager to work with."""
    assert await hass.config_entries.async_unload(logical_devices_entry.entry_id)
    await hass.async_block_till_done()

    if command == "subscribe":
        # Subscribing needs no manager, so it can outlive a reload.
        assert await _call(client, command, **payload) is None
    else:
        assert await _error(client, command, **payload) == "not_found"


async def test_commands_reject_malformed_messages(
    client: MockHAClientWebSocket,
) -> None:
    """Missing or mistyped fields are format errors, not server errors."""
    assert await _error(client, "device/create") == "invalid_format"
    assert (
        await _error(client, "device/delete", logical_device_id=5) == "invalid_format"
    )
    assert (
        await _error(client, "proxy/create", logical_device_id="x") == "invalid_format"
    )
    assert (
        await _error(client, "device/bind", logical_device_id="x", bindings={"a": 5})
        == "invalid_format"
    )
    assert (
        await _error(
            client,
            "device/create",
            name="x",
            proxies=[{"backing_entity_id": "switch.a", "bound": "yes"}],
        )
        == "invalid_format"
    )
    assert await _error(client, "list", unexpected=True) == "invalid_format"
