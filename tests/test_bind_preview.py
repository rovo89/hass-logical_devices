"""Tests for the entity suggestions when a logical device moves to a backing device."""

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryDisabler
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.bind_preview import (
    ProxyBindingPreview,
    preview_device_binding,
)
from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.models import ProxyDefinition


class Backing:
    """Create backing devices and their entities in the registries."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the registries and the config entry of the devices."""
        self.hass = hass
        self.entry = MockConfigEntry(domain="test")
        self.entry.add_to_hass(hass)

    def device(self, name: str) -> str:
        """Register a device and return its ID."""
        return (
            dr.async_get(self.hass)
            .async_get_or_create(
                config_entry_id=self.entry.entry_id,
                identifiers={("test", name)},
                name=name,
            )
            .id
        )

    def entity(
        self, device_id: str | None, domain: str, unique_id: str, **kwargs: Any
    ) -> str:
        """Register an entity of a device and return its entity ID."""
        return (
            er.async_get(self.hass)
            .async_get_or_create(
                domain,
                "test",
                unique_id,
                config_entry=self.entry,
                device_id=device_id,
                **kwargs,
            )
            .entity_id
        )

    def proxy(
        self, entity_id: str, *, bound: bool = True, **kwargs: Any
    ) -> ProxyDefinition:
        """Describe a proxy that is backed by a registered entity."""
        entry = er.async_get(self.hass).async_get(entity_id)
        platform = entity_id.partition(".")[0]
        return ProxyDefinition.from_dict(
            {
                "id": f"proxy-{entity_id}",
                "logical_device_id": "logical-device",
                "platform": platform,
                "backing_entity_id": entity_id,
                "backing_entity_registry_id": entry.id if entry is not None else None,
                "bound": bound,
                **kwargs,
            }
        )


@pytest.fixture
def backing(hass: HomeAssistant) -> Backing:
    """Return a factory for backing devices and entities."""
    return Backing(hass)


def _preview(
    hass: HomeAssistant, proxies: list[ProxyDefinition], device_id: str
) -> dict[str, ProxyBindingPreview]:
    """Return the previews by proxy ID."""
    return {
        preview.proxy_id: preview
        for preview in preview_device_binding(hass, proxies, device_id)
    }


def _suggestions(
    hass: HomeAssistant, proxy: ProxyDefinition, device_id: str
) -> tuple[tuple[str, ...], str | None]:
    """Return the candidates and the suggestion for one proxy."""
    preview = _preview(hass, [proxy], device_id)[proxy.id]
    return preview.candidates, preview.suggested


async def test_translation_keys_identify_the_role_of_an_entity(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Entities with the same translation key have the same role on every device."""
    old, new = backing.device("old"), backing.device("new")
    old_power = backing.entity(old, "sensor", "o-1", translation_key="power")
    backing.entity(old, "sensor", "o-2", translation_key="voltage")
    backing.entity(new, "sensor", "n-9", translation_key="voltage")
    new_power = backing.entity(new, "sensor", "n-7", translation_key="power")

    candidates, suggested = _suggestions(hass, backing.proxy(old_power), new)

    assert len(candidates) == 2  # noqa: PLR2004
    assert suggested == new_power


async def test_the_entity_name_identifies_the_role_without_the_device_name(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Names that start with the device's name are compared without it."""
    old, new = backing.device("Plug old"), backing.device("Plug new")
    old_power = backing.entity(old, "sensor", "o-1", original_name="Plug old Power")
    backing.entity(old, "sensor", "o-2", original_name="Plug old Voltage")
    new_power = backing.entity(new, "sensor", "n-1", original_name="Plug new Power")
    backing.entity(new, "sensor", "n-2", original_name="Plug new Voltage")

    assert _suggestions(hass, backing.proxy(old_power), new)[1] == new_power


async def test_the_unique_id_tells_unnamed_entities_apart(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Without names, the unique ID after the device's shared prefix is the role."""
    old, new = backing.device("old"), backing.device("new")
    old_first = backing.entity(old, "switch", "AA11_switch_relay_1")
    old_second = backing.entity(old, "switch", "AA11_switch_relay_2")
    backing.entity(old, "sensor", "AA11_sensor_energy")
    new_first = backing.entity(new, "switch", "BB22_switch_relay_1")
    new_second = backing.entity(new, "switch", "BB22_switch_relay_2")
    backing.entity(new, "sensor", "BB22_sensor_energy")

    assert _suggestions(hass, backing.proxy(old_first), new) == (
        (new_first, new_second),
        new_first,
    )
    assert _suggestions(hass, backing.proxy(old_second), new)[1] == new_second


async def test_a_prefix_is_cut_at_a_separator(
    hass: HomeAssistant, backing: Backing
) -> None:
    """A letter that all unique IDs of a device share is not part of its prefix."""
    old, new = backing.device("old"), backing.device("new")
    # Every unique ID of the old device starts with an s after the device's prefix,
    # on the new device the entities start with different letters.
    old_switch = backing.entity(old, "switch", "AA11-switch-1")
    backing.entity(old, "sensor", "AA11-sensor-1")
    new_switch = backing.entity(new, "switch", "BB22-switch-1")
    backing.entity(new, "switch", "BB22-switch-2")
    backing.entity(new, "sensor", "BB22-sensor-1")
    backing.entity(new, "binary_sensor", "BB22-binary-1")

    assert _suggestions(hass, backing.proxy(old_switch), new)[1] == new_switch


async def test_a_device_with_one_entity_has_no_unique_id_role(
    hass: HomeAssistant, backing: Backing
) -> None:
    """A lone entity shares its prefix with no other, so it has no role to match."""
    old, new = backing.device("old"), backing.device("new")
    lone = backing.entity(old, "switch", "AA11-relay-1")
    backing.entity(new, "switch", "BB22-relay-1")
    backing.entity(new, "switch", "BB22-relay-2")

    assert _suggestions(hass, backing.proxy(lone), new)[1] is None


async def test_the_only_candidate_is_suggested(
    hass: HomeAssistant, backing: Backing
) -> None:
    """With one candidate left, there is nothing to choose."""
    old, new = backing.device("old"), backing.device("new")
    last = backing.entity(old, "switch", "a-1", original_name="Heater")
    only = backing.entity(new, "switch", "b-1", original_name="Boiler")
    backing.entity(new, "sensor", "b-2", original_name="Boiler")

    assert _suggestions(hass, backing.proxy(last), new) == ((only,), only)
    backing.entity(new, "switch", "b-3", original_name="Pump")
    assert _suggestions(hass, backing.proxy(last), new)[1] is None


async def test_the_only_candidate_is_suggested_when_the_last_entity_is_gone(
    hass: HomeAssistant, backing: Backing
) -> None:
    """A proxy whose backing entity was deleted can still be moved."""
    old, new = backing.device("old"), backing.device("new")
    last = backing.entity(old, "switch", "a-1")
    proxy = backing.proxy(last)
    er.async_get(hass).async_remove(last)
    only = backing.entity(new, "switch", "b-1")

    assert _suggestions(hass, proxy, new) == ((only,), only)


async def test_classes_decide_between_entities_without_a_role(
    hass: HomeAssistant, backing: Backing
) -> None:
    """The device class and the state class tell apart entities that have no role."""
    old, new = backing.device("old"), backing.device("new")
    energy = backing.entity(
        old,
        "sensor",
        "a-1",
        original_device_class="energy",
        capabilities={"state_class": "total"},
    )
    new_energy = backing.entity(
        new,
        "sensor",
        "b-1",
        original_device_class="energy",
        capabilities={"state_class": "total"},
    )
    backing.entity(
        new,
        "sensor",
        "b-2",
        original_device_class="power",
        capabilities={"state_class": "measurement"},
    )
    backing.entity(
        new,
        "sensor",
        "b-3",
        original_device_class="energy",
        capabilities={"state_class": "total_increasing"},
    )

    assert _suggestions(hass, backing.proxy(energy), new)[1] == new_energy
    backing.entity(
        new,
        "sensor",
        "b-4",
        original_device_class="energy",
        capabilities={"state_class": "total"},
    )
    assert _suggestions(hass, backing.proxy(energy), new)[1] is None


async def test_the_state_is_preferred_to_the_registry_for_classes(
    hass: HomeAssistant, backing: Backing
) -> None:
    """The classes that the entities report now count, not those they registered."""
    old, new = backing.device("old"), backing.device("new")
    last = backing.entity(old, "sensor", "a-1", original_device_class="power")
    registered = backing.entity(new, "sensor", "b-1", original_device_class="power")
    reporting = backing.entity(new, "sensor", "b-2")
    energy = {"device_class": "energy", "state_class": "total"}
    hass.states.async_set(last, "5", energy)
    hass.states.async_set(reporting, "5", energy)

    assert registered != reporting
    assert _suggestions(hass, backing.proxy(last), new)[1] == reporting


async def test_classes_are_taken_from_the_state_without_a_registry_entry(
    hass: HomeAssistant, backing: Backing
) -> None:
    """A proxy backed by an entity without a registry entry is matched by state."""
    new = backing.device("new")
    hass.states.async_set(
        "sensor.legacy", "5", {"device_class": "power", "state_class": "measurement"}
    )
    backing.entity(new, "sensor", "b-1", original_device_class="energy")
    power = backing.entity(new, "sensor", "b-2", original_device_class="power")
    hass.states.async_set(
        power, "5", {"device_class": "power", "state_class": "measurement"}
    )
    proxy = backing.proxy("sensor.legacy")

    assert proxy.backing_entity_registry_id is None
    assert _suggestions(hass, proxy, new)[1] == power


async def test_disabled_entities_are_no_candidates(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Entities that are disabled are neither shown nor suggested."""
    old, new = backing.device("old"), backing.device("new")
    last = backing.entity(old, "switch", "a-1", original_name="Relay")
    backing.entity(
        new,
        "switch",
        "b-1",
        original_name="Relay",
        disabled_by=RegistryEntryDisabler.INTEGRATION,
    )
    enabled = backing.entity(new, "switch", "b-2", original_name="Other")

    assert _suggestions(hass, backing.proxy(last), new) == ((enabled,), enabled)


async def test_candidates_are_valid_for_the_proxy(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Candidates have the proxy's platform and fit its running total."""
    old, new = backing.device("old"), backing.device("new")
    relay = backing.entity(old, "switch", "a-1")
    total = backing.entity(
        old,
        "sensor",
        "a-2",
        unit_of_measurement="kWh",
        capabilities={"state_class": "total"},
    )
    new_relay = backing.entity(new, "switch", "b-1")
    backing.entity(new, "light", "b-2")
    new_total = backing.entity(
        new,
        "sensor",
        "b-3",
        unit_of_measurement="Wh",
        capabilities={"state_class": "total_increasing"},
    )
    backing.entity(
        new,
        "sensor",
        "b-4",
        unit_of_measurement="W",
        capabilities={"state_class": "measurement"},
    )
    backing.entity(
        new,
        "sensor",
        "b-5",
        unit_of_measurement="m³",
        capabilities={"state_class": "total"},
    )
    # An entity of this integration can never back a proxy.
    er.async_get(hass).async_get_or_create("switch", DOMAIN, "p-1", device_id=new)
    relay_proxy = backing.proxy(relay)
    running_total = backing.proxy(total, running_total=True, running_total_unit="kWh")

    previews = _preview(hass, [relay_proxy, running_total], new)

    assert previews[relay_proxy.id].candidates == (new_relay,)
    # Wh converts to kWh, while power and water are no usable counters.
    assert previews[running_total.id].candidates == (new_total,)


async def test_an_unbound_proxy_is_matched_by_its_last_backing_entity(
    hass: HomeAssistant, backing: Backing
) -> None:
    """A disconnected proxy still has a role, which the last entity tells."""
    old, new = backing.device("old"), backing.device("new")
    power = backing.entity(old, "sensor", "a-1", translation_key="power")
    backing.entity(old, "sensor", "a-2", translation_key="voltage")
    backing.entity(new, "sensor", "b-1", translation_key="voltage")
    new_power = backing.entity(new, "sensor", "b-2", translation_key="power")

    unbound = backing.proxy(power, bound=False)

    assert _suggestions(hass, unbound, new)[1] == new_power


async def test_the_preview_covers_every_proxy_in_order(
    hass: HomeAssistant, backing: Backing
) -> None:
    """Each proxy of the logical device gets its own entry, even without matches."""
    old, new = backing.device("old"), backing.device("new")
    relay = backing.entity(old, "switch", "a-1")
    sensor = backing.entity(old, "sensor", "a-2")
    new_relay = backing.entity(new, "switch", "b-1")
    proxies = [backing.proxy(sensor), backing.proxy(relay)]

    assert preview_device_binding(hass, proxies, new) == (
        ProxyBindingPreview(proxies[0].id, (), None),
        ProxyBindingPreview(proxies[1].id, (new_relay,), new_relay),
    )
    assert preview_device_binding(hass, [], new) == ()
    assert preview_device_binding(hass, proxies, backing.device("empty")) == (
        ProxyBindingPreview(proxies[0].id, (), None),
        ProxyBindingPreview(proxies[1].id, (), None),
    )
