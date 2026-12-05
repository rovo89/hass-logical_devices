"""The admin sidebar panel for managing logical devices."""

from pathlib import Path
from typing import TYPE_CHECKING, Final
from urllib.parse import quote

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

PANEL_URL_PATH: Final = "logical-devices"
PANEL_COMPONENT_NAME: Final = "logical-devices-panel"
PANEL_ICON: Final = "mdi:link-variant"
PANEL_TITLE: Final = "Logical Devices"
PANEL_TITLE_DE: Final = "Logische Geräte"
PANEL_MODULE: Final = "logical-devices-panel.js"
FRONTEND_URL_PATH: Final = f"/{DOMAIN}/frontend"
FRONTEND_DIRECTORY: Final = Path(__file__).parent / "frontend"

_DATA_STATIC_PATH_REGISTERED: HassKey[bool] = HassKey(
    f"{DOMAIN}_static_path_registered"
)


async def async_register_static_path(hass: HomeAssistant) -> None:
    """Serve the panel's frontend files, once per Home Assistant run."""
    if hass.data.get(_DATA_STATIC_PATH_REGISTERED):
        return
    hass.data[_DATA_STATIC_PATH_REGISTERED] = True
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL_PATH, str(FRONTEND_DIRECTORY))]
    )


async def async_register_panel(hass: HomeAssistant) -> None:
    """Register the admin-only sidebar panel, replacing an earlier registration.

    The replacement happens without yielding to the event loop, so no client can
    observe the panel as missing.
    """
    title = PANEL_TITLE_DE if hass.config.language.startswith("de") else PANEL_TITLE
    version = await _async_asset_version(hass)
    frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT_NAME,
        sidebar_title=title,
        sidebar_icon=PANEL_ICON,
        module_url=f"{FRONTEND_URL_PATH}/{PANEL_MODULE}?v={version}",
        require_admin=True,
    )


@callback
def async_schedule_panel_removal(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the panel once the entry stays unloaded.

    A reload unloads and sets up the entry while holding its setup lock. An open
    panel that disappears in between makes the frontend navigate away from it, so
    the removal waits for the lock and applies only if nothing set the entry up
    again. The next setup registers the panel anew.
    """
    hass.async_create_task(
        _async_remove_panel_unless_loaded(hass, entry),
        f"{DOMAIN} panel removal",
    )


async def _async_remove_panel_unless_loaded(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Remove the panel when the entry is not loaded after the operation ends."""
    async with entry.setup_lock:
        if entry.state is not ConfigEntryState.LOADED:
            frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)


async def _async_asset_version(hass: HomeAssistant) -> str:
    """Return a cache-busting version of the panel module.

    The integration version changes with every release, the modification time also
    with every rebuilt bundle during development.
    """
    integration = await async_get_integration(hass, DOMAIN)
    version = str(integration.version) if integration.version else "unknown"
    try:
        modified = (
            await hass.async_add_executor_job((FRONTEND_DIRECTORY / PANEL_MODULE).stat)
        ).st_mtime
    except OSError:
        return quote(version, safe="")
    return quote(f"{version}-{int(modified)}", safe="")
