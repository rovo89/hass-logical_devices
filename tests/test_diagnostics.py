"""Tests for privacy-preserving Logical Devices diagnostics."""

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock, patch

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.logical_devices.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.logical_devices.models import LogicalDevice, ProxyDefinition

if TYPE_CHECKING:
    from pathlib import Path

    from custom_components.logical_devices import LogicalDevicesConfigEntry


@dataclass
class FakeRegistryEntry:
    """Minimal backing entity-registry entry."""

    entity_id: str


class FakeEntityRegistry:
    """Resolve configured proxy and backing registry identities."""

    def __init__(
        self,
        *,
        proxy_entity_ids: dict[tuple[str, str, str], str] | None = None,
        backing_entries: dict[str, FakeRegistryEntry] | None = None,
    ) -> None:
        """Initialize registry fixtures."""
        self.proxy_entity_ids = proxy_entity_ids or {}
        self.backing_entries = backing_entries or {}

    def async_get_entity_id(
        self,
        domain: str,
        platform: str,
        unique_id: str,
    ) -> str | None:
        """Return a proxy entity ID by stable registry identity."""
        return self.proxy_entity_ids.get((domain, platform, unique_id))

    def async_get(self, registry_id: str) -> FakeRegistryEntry | None:
        """Return a backing registry entry by UUID."""
        return self.backing_entries.get(registry_id)


def _hass(tmp_path: Path) -> HomeAssistant:
    """Create a minimal Home Assistant instance."""
    return HomeAssistant(str(tmp_path))


def _entry(
    logical_devices: tuple[LogicalDevice, ...],
    proxies: tuple[ProxyDefinition, ...],
) -> LogicalDevicesConfigEntry:
    """Create a typed config-entry stand-in with runtime definitions."""
    manager = Mock(logical_devices=logical_devices, proxies=proxies)
    return cast(
        "LogicalDevicesConfigEntry",
        Mock(runtime_data=manager, version=1),
    )


async def test_healthy_diagnostics_are_structural_and_redacted(tmp_path: Path) -> None:
    """Healthy diagnostics expose structure without identifiers or state data."""
    hass = _hass(tmp_path)
    device = LogicalDevice("private-device-id")
    proxy = ProxyDefinition(
        id="private-proxy-id",
        logical_device_id=device.id,
        platform="sensor",
        backing_entity_id="sensor.private_voltage",
        backing_entity_registry_id="private-backing-registry-id",
    )
    hass.states.async_set(
        "sensor.private_voltage",
        "118.27",
        {"private_attribute": "private-value"},
    )
    registry = FakeEntityRegistry(
        proxy_entity_ids={
            ("sensor", "logical_devices", proxy.id): "sensor.private_proxy"
        },
        backing_entries={
            "private-backing-registry-id": FakeRegistryEntry("sensor.private_voltage")
        },
    )

    with patch.object(er, "async_get", return_value=registry):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((device,), (proxy,)),
        )

    assert diagnostics["logical_device_count"] == 1
    assert diagnostics["proxy_count"] == 1
    assert diagnostics["proxy_platform_counts"] == {
        "binary_sensor": 0,
        "button": 0,
        "climate": 0,
        "cover": 0,
        "fan": 0,
        "light": 0,
        "number": 0,
        "select": 0,
        "sensor": 1,
        "switch": 0,
    }
    proxy_diagnostics = diagnostics["proxies"][0]
    assert proxy_diagnostics["proxy_id"] == "item01"
    assert proxy_diagnostics["logical_device_id"] == "item02"
    assert proxy_diagnostics["proxy_entity_id"] == "item03"
    assert proxy_diagnostics["resolved_backing_entity_id"] == "item04"
    assert proxy_diagnostics["logical_device_exists"]
    assert proxy_diagnostics["proxy_registry_entry_exists"]
    assert proxy_diagnostics["backing_registry_entry_exists"]
    assert proxy_diagnostics["backing_entity_exists"]
    assert proxy_diagnostics["backing_available"]
    assert proxy_diagnostics["backing_domain_matches"]
    assert proxy_diagnostics["warnings"] == []

    serialized = json.dumps(diagnostics)
    for private_value in (
        "private-device-id",
        "Private pump",
        "private-area",
        "private-proxy-id",
        "Private voltage",
        "sensor.private_voltage",
        "private-backing-registry-id",
        "sensor.private_proxy",
        "118.27",
        "private_attribute",
        "private-value",
    ):
        assert private_value not in serialized


async def test_diagnostic_aliases_preserve_identifier_relationships(
    tmp_path: Path,
) -> None:
    """Repeated identifiers share aliases without exposing their values."""
    hass = _hass(tmp_path)
    device = LogicalDevice("shared-device-id")
    proxies = (
        ProxyDefinition(
            id="first-proxy-id",
            logical_device_id=device.id,
            platform="sensor",
            backing_entity_id="sensor.shared_source",
        ),
        ProxyDefinition(
            id="second-proxy-id",
            logical_device_id=device.id,
            platform="sensor",
            backing_entity_id="sensor.shared_source",
        ),
    )
    hass.states.async_set("sensor.shared_source", "42")
    registry = FakeEntityRegistry(
        proxy_entity_ids={
            ("sensor", "logical_devices", proxies[0].id): "sensor.first_proxy",
            ("sensor", "logical_devices", proxies[1].id): "sensor.second_proxy",
        }
    )

    with patch.object(er, "async_get", return_value=registry):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((device,), proxies),
        )

    first, second = diagnostics["proxies"]
    assert first["proxy_id"] != second["proxy_id"]
    assert first["proxy_entity_id"] != second["proxy_entity_id"]
    assert first["logical_device_id"] == second["logical_device_id"]
    assert first["resolved_backing_entity_id"] == second["resolved_backing_entity_id"]

    serialized = json.dumps(diagnostics)
    for private_value in (
        "shared-device-id",
        "first-proxy-id",
        "second-proxy-id",
        "sensor.shared_source",
        "sensor.first_proxy",
        "sensor.second_proxy",
    ):
        assert private_value not in serialized


async def test_diagnostics_report_registry_and_definition_problems(
    tmp_path: Path,
) -> None:
    """Structural inconsistencies produce explicit warning codes."""
    hass = _hass(tmp_path)
    proxy = ProxyDefinition(
        id="proxy-id",
        logical_device_id="missing-device-id",
        platform="sensor",
        backing_entity_id="switch.wrong_domain",
        backing_entity_registry_id="missing-registry-id",
    )

    with patch.object(er, "async_get", return_value=FakeEntityRegistry()):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((), (proxy,)),
        )

    proxy_diagnostics = diagnostics["proxies"][0]
    assert not proxy_diagnostics["logical_device_exists"]
    assert not proxy_diagnostics["proxy_registry_entry_exists"]
    assert not proxy_diagnostics["backing_registry_entry_exists"]
    assert not proxy_diagnostics["backing_entity_exists"]
    assert not proxy_diagnostics["backing_available"]
    assert not proxy_diagnostics["backing_domain_matches"]
    assert proxy_diagnostics["warnings"] == [
        "missing_logical_device",
        "missing_proxy_registry_entry",
        "missing_backing_registry_entry",
        "missing_backing_entity",
        "backing_domain_mismatch",
    ]


async def test_entity_id_only_unavailable_backing_is_reported(tmp_path: Path) -> None:
    """Entity-ID-only sources report availability without inventing registry data."""
    hass = _hass(tmp_path)
    device = LogicalDevice("device-id")
    proxy = ProxyDefinition(
        id="proxy-id",
        logical_device_id=device.id,
        platform="sensor",
        backing_entity_id="sensor.source",
    )
    hass.states.async_set("sensor.source", STATE_UNAVAILABLE)
    registry = FakeEntityRegistry(
        proxy_entity_ids={("sensor", "logical_devices", proxy.id): "sensor.proxy"}
    )

    with patch.object(er, "async_get", return_value=registry):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((device,), (proxy,)),
        )

    proxy_diagnostics = diagnostics["proxies"][0]
    assert not proxy_diagnostics["backing_registry_id_stored"]
    assert proxy_diagnostics["backing_registry_entry_exists"] is None
    assert proxy_diagnostics["backing_entity_exists"]
    assert not proxy_diagnostics["backing_available"]
    assert proxy_diagnostics["warnings"] == ["backing_unavailable"]


async def test_unbound_proxy_reports_no_backing_faults(tmp_path: Path) -> None:
    """A deliberately disconnected proxy is reported as unbound, not broken."""
    hass = _hass(tmp_path)
    device = LogicalDevice("private-device-id")
    proxy = ProxyDefinition(
        id="private-proxy-id",
        logical_device_id=device.id,
        platform="switch",
        backing_entity_id="switch.private_relay",
        backing_entity_registry_id="private-backing-registry-id",
        bound=False,
    )
    registry = FakeEntityRegistry(
        proxy_entity_ids={
            ("switch", "logical_devices", proxy.id): "switch.private_proxy"
        },
    )

    with patch.object(er, "async_get", return_value=registry):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((device,), (proxy,)),
        )

    proxy_diagnostics = diagnostics["proxies"][0]
    assert proxy_diagnostics["bound"] is False
    assert proxy_diagnostics["resolved_backing_entity_id"] is None
    assert proxy_diagnostics["backing_registry_entry_exists"] is None
    assert proxy_diagnostics["warnings"] == []
    assert "private" not in json.dumps(diagnostics)


async def test_running_totals_sharing_a_backing_are_flagged(tmp_path: Path) -> None:
    """Two running totals on one backing counter would double count it."""
    hass = _hass(tmp_path)
    device = LogicalDevice("private-device-id")
    proxies = tuple(
        ProxyDefinition(
            id=f"private-proxy-{index}",
            logical_device_id=device.id,
            platform="sensor",
            backing_entity_id="sensor.private_meter",
            running_total=True,
            running_total_unit="kWh",
        )
        for index in range(2)
    )
    mirror = ProxyDefinition(
        id="private-mirror",
        logical_device_id=device.id,
        platform="sensor",
        backing_entity_id="sensor.private_meter",
    )
    hass.states.async_set("sensor.private_meter", "100")
    registry = FakeEntityRegistry(
        proxy_entity_ids={
            ("sensor", "logical_devices", proxy.id): f"sensor.{proxy.id}"
            for proxy in (*proxies, mirror)
        },
    )

    with patch.object(er, "async_get", return_value=registry):
        diagnostics = await async_get_config_entry_diagnostics(
            hass,
            _entry((device,), (*proxies, mirror)),
        )

    first, second, mirrored = diagnostics["proxies"]
    assert first["running_total"] is True
    assert first["warnings"] == ["shared_running_total_backing"]
    assert second["warnings"] == ["shared_running_total_backing"]
    assert mirrored["running_total"] is False
    assert mirrored["warnings"] == []
