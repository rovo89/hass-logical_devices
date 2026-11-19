"""Config and management flows for Logical Devices."""

from typing import TYPE_CHECKING, Any

import probatio
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .const import (
    ACTION_CREATE,
    ACTION_CREATE_PROXY,
    ACTION_DELETE,
    ACTION_DELETE_PROXY,
    ACTION_REBIND_PROXY,
    ACTION_RENAME,
    ACTION_RENAME_PROXY,
    CONF_ACTION,
    CONF_AREA_ID,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_NAME,
    CONF_PROXY_ID,
    DOMAIN,
    INTEGRATION_NAME,
)

if TYPE_CHECKING:
    from .models import ProxyPlatform

SUPPORTED_PROXY_DOMAINS: tuple[ProxyPlatform, ...] = (
    "binary_sensor",
    "sensor",
    "switch",
)


class LogicalDevicesConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle initial setup."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the singleton integration entry."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title=INTEGRATION_NAME, data={})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the logical device management flow."""
        return LogicalDevicesOptionsFlow()


class LogicalDevicesOptionsFlow(config_entries.OptionsFlow):
    """Manage logical devices using native Home Assistant forms."""

    _rebind_proxy_id: str | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a logical-device operation."""
        manager = self.config_entry.runtime_data
        actions = {ACTION_CREATE: "Create logical device"}
        if manager.logical_devices:
            actions |= {
                ACTION_CREATE_PROXY: "Create proxy",
                ACTION_RENAME: "Rename or move logical device",
                ACTION_DELETE: "Delete logical device",
            }
        if manager.proxies:
            actions[ACTION_RENAME_PROXY] = "Rename proxy"
            actions[ACTION_REBIND_PROXY] = "Change proxy source"
            actions[ACTION_DELETE_PROXY] = "Delete proxy"
        if user_input is not None:
            step = {
                ACTION_CREATE: self.async_step_create,
                ACTION_CREATE_PROXY: self.async_step_create_proxy,
                ACTION_RENAME: self.async_step_rename,
                ACTION_RENAME_PROXY: self.async_step_rename_proxy,
                ACTION_REBIND_PROXY: self.async_step_rebind_proxy,
                ACTION_DELETE_PROXY: self.async_step_delete_proxy,
                ACTION_DELETE: self.async_step_delete,
            }.get(user_input[CONF_ACTION])
            if step is None:  # The selector constrains this value.
                raise ValueError(user_input[CONF_ACTION])
            return await step()
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ACTION): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=value, label=label)
                                for value, label in actions.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_create_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a proxy backed by an existing Home Assistant entity."""
        errors: dict[str, str] = {}
        if user_input is not None:
            backing_entity_id = user_input[CONF_BACKING_ENTITY_ID]
            platform = self._proxy_platform(backing_entity_id)
            registry_entry = er.async_get(self.hass).async_get(backing_entity_id)
            if (
                platform is None
                or (
                    registry_entry is None
                    and self.hass.states.get(backing_entity_id) is None
                )
                or (registry_entry is not None and registry_entry.platform == DOMAIN)
            ):
                errors["base"] = "invalid_backing_entity"
            else:
                await self.config_entry.runtime_data.async_create_proxy(
                    user_input[CONF_DEVICE_ID],
                    name=user_input[CONF_NAME],
                    platform=platform,
                    backing_entity_id=backing_entity_id,
                    backing_entity_registry_id=(
                        registry_entry.id if registry_entry is not None else None
                    ),
                )
                self.hass.config_entries.async_schedule_reload(
                    self.config_entry.entry_id
                )
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="create_proxy",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_DEVICE_ID): self._device_selector(),
                    probatio.Required(CONF_NAME): selector.TextSelector(),
                    probatio.Required(CONF_BACKING_ENTITY_ID): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain=list(SUPPORTED_PROXY_DOMAINS)
                        )
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_create(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a logical device."""
        if user_input is not None:
            await self.config_entry.runtime_data.async_create(
                user_input[CONF_NAME], user_input.get(CONF_AREA_ID)
            )
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="create",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_NAME): selector.TextSelector(),
                    probatio.Optional(CONF_AREA_ID): selector.AreaSelector(),
                }
            ),
        )

    async def async_step_rename_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Rename a proxy while preserving its identity and backing source."""
        if user_input is not None:
            await self.config_entry.runtime_data.async_rename_proxy(
                user_input[CONF_PROXY_ID],
                name=user_input[CONF_NAME],
            )
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="rename_proxy",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_PROXY_ID): self._proxy_selector(),
                    probatio.Required(CONF_NAME): selector.TextSelector(),
                }
            ),
        )

    async def async_step_rebind_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select a proxy whose backing source should change."""
        if user_input is not None:
            self._rebind_proxy_id = user_input[CONF_PROXY_ID]
            return await self.async_step_rebind_proxy_source()
        return self.async_show_form(
            step_id="rebind_proxy",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_PROXY_ID): self._proxy_selector()}
            ),
        )

    async def async_step_rebind_proxy_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select and persist a new same-platform backing entity."""
        if self._rebind_proxy_id is None:
            return await self.async_step_rebind_proxy()
        manager = self.config_entry.runtime_data
        proxy = manager.get_proxy(self._rebind_proxy_id)
        errors: dict[str, str] = {}
        if user_input is not None:
            backing_entity_id = user_input[CONF_BACKING_ENTITY_ID]
            registry_entry = er.async_get(self.hass).async_get(backing_entity_id)
            if (
                self._proxy_platform(backing_entity_id) != proxy.platform
                or (
                    registry_entry is None
                    and self.hass.states.get(backing_entity_id) is None
                )
                or (registry_entry is not None and registry_entry.platform == DOMAIN)
            ):
                errors["base"] = "invalid_backing_entity"
            else:
                await manager.async_rebind_proxy(
                    proxy.id,
                    backing_entity_id=backing_entity_id,
                    backing_entity_registry_id=(
                        registry_entry.id if registry_entry is not None else None
                    ),
                )
                self.hass.config_entries.async_schedule_reload(
                    self.config_entry.entry_id
                )
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="rebind_proxy_source",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_BACKING_ENTITY_ID): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain=proxy.platform)
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_rename(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Rename or move a logical device."""
        manager = self.config_entry.runtime_data
        if user_input is not None:
            await manager.async_update(
                user_input[CONF_DEVICE_ID],
                name=user_input[CONF_NAME],
                area_id=user_input.get(CONF_AREA_ID),
            )
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="rename",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_DEVICE_ID): self._device_selector(),
                    probatio.Required(CONF_NAME): selector.TextSelector(),
                    probatio.Optional(CONF_AREA_ID): selector.AreaSelector(),
                }
            ),
        )

    async def async_step_delete(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete a logical device after explicit confirmation."""
        if user_input is not None:
            await self.config_entry.runtime_data.async_delete(
                user_input[CONF_DEVICE_ID]
            )
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="delete",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_DEVICE_ID): self._device_selector()}
            ),
            description_placeholders={"warning": "This cannot be undone."},
        )

    async def async_step_delete_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete a proxy after explicit confirmation."""
        if user_input is not None:
            await self.config_entry.runtime_data.async_delete_proxy(
                user_input[CONF_PROXY_ID]
            )
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="delete_proxy",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_PROXY_ID): self._proxy_selector()}
            ),
            description_placeholders={
                "warning": "This removes the proxy entity but not its backing entity."
            },
        )

    def _device_selector(self) -> selector.SelectSelector:
        """Return a selector containing integration-owned logical devices."""
        logical_devices = sorted(
            self.config_entry.runtime_data.logical_devices,
            key=lambda device: (device.name.casefold(), device.name, device.id),
        )
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value=device.id, label=device.name)
                    for device in logical_devices
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    def _proxy_selector(self) -> selector.SelectSelector:
        """Return a selector containing integration-owned proxies."""
        manager = self.config_entry.runtime_data
        proxies_by_name = sorted(
            (
                (manager.get(proxy.logical_device_id).name, proxy)
                for proxy in manager.proxies
            ),
            key=lambda item: (
                item[0].casefold(),
                item[1].name.casefold(),
                item[0],
                item[1].name,
                item[1].id,
            ),
        )
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(
                        value=proxy.id,
                        label=f"{device_name} / {proxy.name}",
                    )
                    for device_name, proxy in proxies_by_name
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    @staticmethod
    def _proxy_platform(entity_id: str) -> ProxyPlatform | None:
        """Return the supported proxy platform for an entity ID."""
        domain = entity_id.partition(".")[0]
        if domain == "binary_sensor":
            return "binary_sensor"
        if domain == "sensor":
            return "sensor"
        if domain == "switch":
            return "switch"
        return None
