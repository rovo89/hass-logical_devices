"""Tests for the admin sidebar panel and its static files."""

import asyncio
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch
from urllib.parse import quote

import pytest
from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices import async_setup
from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.manager import LogicalDeviceManager
from custom_components.logical_devices.panel import (
    FRONTEND_DIRECTORY,
    PANEL_MODULE,
    PANEL_URL_PATH,
    async_register_panel,
)

if TYPE_CHECKING:
    from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

INTEGRATION_PATH = Path(__file__).parents[1] / "custom_components" / "logical_devices"


def _panel(hass: HomeAssistant) -> frontend.Panel | None:
    """Return the registered panel, if there is one."""
    return hass.data.get(frontend.DATA_PANELS, {}).get(PANEL_URL_PATH)


async def _set_up(hass: HomeAssistant) -> MockConfigEntry:
    """Set up the singleton config entry."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_the_placeholder_panel_module_ships_with_the_integration() -> None:
    """The static directory holds the module that the panel registers."""
    assert FRONTEND_DIRECTORY == INTEGRATION_PATH / "frontend"
    module = (FRONTEND_DIRECTORY / PANEL_MODULE).read_text()
    assert 'customElements.define("logical-devices-panel"' in module
    assert "logical_devices/list" in module


async def test_the_panel_is_registered_for_admins(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """The panel is an admin-only custom panel with the contract's sidebar entry."""
    panel = _panel(hass)

    assert panel is not None
    assert panel.component_name == "custom"
    assert panel.frontend_url_path == "logical-devices"
    assert panel.sidebar_title == "Logical Devices"
    assert panel.sidebar_icon == "mdi:link-variant"
    assert panel.require_admin is True
    assert panel.config is not None
    custom = panel.config["_panel_custom"]
    assert custom["name"] == "logical-devices-panel"
    assert custom["embed_iframe"] is False
    assert custom["trust_external"] is False
    assert "js_url" not in custom
    version = json.loads((INTEGRATION_PATH / "manifest.json").read_text())["version"]
    module_url: str = custom["module_url"]
    prefix = "/logical_devices/frontend/logical-devices-panel.js?v="
    assert module_url.startswith(f"{prefix}{quote(version, safe='')}-")
    assert module_url.rpartition("-")[2].isdigit()


@pytest.mark.parametrize(
    ("language", "title"),
    [
        ("de", "Logische Geräte"),
        ("de-AT", "Logische Geräte"),
        ("en", "Logical Devices"),
        ("fr", "Logical Devices"),
    ],
)
async def test_the_sidebar_title_follows_the_language(
    hass: HomeAssistant, language: str, title: str
) -> None:
    """German installations get a German sidebar title, all others an English one."""
    hass.config.language = language

    await _set_up(hass)

    panel = _panel(hass)
    assert panel is not None
    assert panel.sidebar_title == title


async def test_only_admins_are_offered_the_panel(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
    logical_devices_entry: MockConfigEntry,
) -> None:
    """Home Assistant lists the panel for administrators only."""
    admin = await hass_ws_client(hass)
    await admin.send_json_auto_id({"type": "get_panels"})
    assert PANEL_URL_PATH in (await admin.receive_json())["result"]

    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await reader.send_json_auto_id({"type": "get_panels"})
    assert PANEL_URL_PATH not in (await reader.receive_json())["result"]


async def test_the_panel_is_removed_with_the_entry_and_returns_with_it(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """The panel exists exactly while the config entry is set up."""
    assert _panel(hass) is not None

    assert await hass.config_entries.async_unload(logical_devices_entry.entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is None

    assert await hass.config_entries.async_setup(logical_devices_entry.entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is not None


async def test_the_panel_is_removed_when_the_entry_is_disabled_or_deleted(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """Disabling or deleting the entry takes the panel out of the sidebar."""
    entry_id = logical_devices_entry.entry_id

    await hass.config_entries.async_set_disabled_by(entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert _panel(hass) is None

    await hass.config_entries.async_set_disabled_by(entry_id, None)
    await hass.async_block_till_done()
    assert _panel(hass) is not None

    await hass.config_entries.async_remove(entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is None


async def test_a_reload_never_makes_the_panel_disappear(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """An open panel survives the reload that every change to the proxies causes.

    Without the panel the frontend leaves it for the default panel, so the panel
    must stay registered wherever the reload yields to the event loop.
    """
    load = LogicalDeviceManager.async_load
    missing: list[str] = []
    reloading = True

    async def slow_load(manager: LogicalDeviceManager) -> None:
        # Storage reads take time on a real system; let others run meanwhile.
        for _ in range(3):
            await asyncio.sleep(0)
        await load(manager)

    async def watch() -> None:
        while reloading:
            if _panel(hass) is None:
                missing.append(str(logical_devices_entry.state))
            await asyncio.sleep(0)

    watcher = hass.async_create_background_task(watch(), "panel watcher")
    with patch.object(LogicalDeviceManager, "async_load", slow_load):
        assert await hass.config_entries.async_reload(logical_devices_entry.entry_id)
    reloading = False
    await watcher
    await hass.async_block_till_done()

    assert missing == []
    assert _panel(hass) is not None


async def test_the_panel_is_removed_when_the_entry_does_not_come_back(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """A reload whose setup fails leaves no panel for an entry that is not loaded."""
    with patch(
        "custom_components.logical_devices.LogicalDeviceManager.async_load",
        side_effect=RuntimeError("storage unreadable"),
    ):
        assert not await hass.config_entries.async_reload(
            logical_devices_entry.entry_id
        )
        await hass.async_block_till_done()

    assert _panel(hass) is None
    assert await hass.config_entries.async_reload(logical_devices_entry.entry_id)
    await hass.async_block_till_done()
    assert _panel(hass) is not None


async def test_registering_the_panel_again_replaces_it(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """Registering twice does not fail and leaves one panel."""
    first = _panel(hass)

    await async_register_panel(hass)

    assert _panel(hass) is not first
    assert _panel(hass) is not None
    assert len(hass.data[frontend.DATA_PANELS]) == len(
        {panel.frontend_url_path for panel in hass.data[frontend.DATA_PANELS].values()}
    )


async def test_the_module_url_changes_when_the_bundle_changes(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry, tmp_path: Path
) -> None:
    """A rebuilt bundle gets a new URL, so that browsers do not keep the old one."""
    bundle = tmp_path / PANEL_MODULE
    bundle.write_text("// bundle")
    os.utime(bundle, (1_700_000_000, 1_700_000_000))

    async def module_url() -> str:
        await async_register_panel(hass)
        panel = _panel(hass)
        assert panel is not None
        assert panel.config is not None
        return str(panel.config["_panel_custom"]["module_url"])

    with patch("custom_components.logical_devices.panel.FRONTEND_DIRECTORY", tmp_path):
        first = await module_url()
        os.utime(bundle, (1_700_000_100, 1_700_000_100))
        second = await module_url()
        bundle.unlink()
        without_bundle = await module_url()

    assert first.endswith("-1700000000")
    assert second.endswith("-1700000100")
    assert "-17" not in without_bundle
    assert without_bundle.startswith(first.rpartition("-")[0])


async def test_the_static_path_serves_the_panel_module(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    logical_devices_entry: MockConfigEntry,
) -> None:
    """The panel's files are available below /logical_devices/frontend."""
    client = await hass_client()

    response = await client.get("/logical_devices/frontend/logical-devices-panel.js")

    assert response.status == 200  # noqa: PLR2004
    assert await response.text() == (FRONTEND_DIRECTORY / PANEL_MODULE).read_text()
    assert (await client.get("/logical_devices/frontend/missing.js")).status == 404  # noqa: PLR2004


async def test_the_static_path_is_registered_once_per_run(
    hass: HomeAssistant, logical_devices_entry: MockConfigEntry
) -> None:
    """Setting the integration up again does not register its routes again."""
    routes = len(list(hass.http.app.router.resources()))

    assert await async_setup(hass, {})
    assert await async_setup(hass, {})
    assert await hass.config_entries.async_reload(logical_devices_entry.entry_id)
    await hass.async_block_till_done()

    assert len(list(hass.http.app.router.resources())) == routes
