"""Config and management flows for Logical Devices."""

from typing import Any

import probatio
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    ACTION_CREATE,
    ACTION_DELETE,
    ACTION_RENAME,
    CONF_ACTION,
    CONF_AREA_ID,
    CONF_DEVICE_ID,
    CONF_NAME,
    DOMAIN,
    INTEGRATION_NAME,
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

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a logical-device operation."""
        manager = self.config_entry.runtime_data
        actions = {ACTION_CREATE: "Create logical device"}
        if manager.logical_devices:
            actions |= {
                ACTION_RENAME: "Rename or move logical device",
                ACTION_DELETE: "Delete logical device",
            }
        if user_input is not None:
            match user_input[CONF_ACTION]:
                case "create":
                    return await self.async_step_create()
                case "rename":
                    return await self.async_step_rename()
                case "delete":
                    return await self.async_step_delete()
                case _:  # The selector constrains this value.
                    raise ValueError(user_input[CONF_ACTION])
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

    def _device_selector(self) -> selector.SelectSelector:
        """Return a selector containing integration-owned logical devices."""
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value=device.id, label=device.name)
                    for device in self.config_entry.runtime_data.logical_devices
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
