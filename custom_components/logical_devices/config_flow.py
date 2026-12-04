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
    ACTION_DELETE_PROXY,
    ACTION_EDIT_DEVICE_DETAILS,
    ACTION_MODIFY,
    ACTION_MODIFY_PROXY,
    ACTION_REBIND_PROXY,
    ACTION_UNBIND_PROXY,
    CONF_ACTION,
    CONF_BACKING_ENTITY_ID,
    CONF_DEVICE_ID,
    CONF_HARDWARE_VERSION,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_MODEL_ID,
    CONF_PROXY_ID,
    CONF_RUNNING_TOTAL,
    CONF_SERIAL_NUMBER,
    CONF_SOFTWARE_VERSION,
    DOMAIN,
    INTEGRATION_NAME,
    MODEL,
)
from .manager import LogicalDeviceDetails
from .running_total import cumulative_unit, units_compatible

if TYPE_CHECKING:
    from .models import ProxyPlatform

SUPPORTED_PROXY_DOMAINS: tuple[ProxyPlatform, ...] = (
    "binary_sensor",
    "button",
    "climate",
    "cover",
    "fan",
    "light",
    "number",
    "select",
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
    _logical_device_id: str | None = None
    _selected_proxy_id: str | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a logical device or select one to manage."""
        manager = self.config_entry.runtime_data
        if user_input is not None:
            action = user_input[CONF_ACTION]
            if action == ACTION_CREATE:
                return await self.async_step_create()
            if action != ACTION_MODIFY:  # The selector constrains this value.
                raise ValueError(action)
            return await self.async_step_select_device()
        action_options = [
            selector.SelectOptionDict(
                value=ACTION_CREATE,
                label="Create new Logical Device",
            ),
        ]
        if manager.logical_devices:
            action_options.append(
                selector.SelectOptionDict(
                    value=ACTION_MODIFY,
                    label="Modify existing Logical Device",
                )
            )
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_ACTION,
                        default=ACTION_CREATE,
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=action_options,
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_select_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select a logical device to manage."""
        manager = self.config_entry.runtime_data
        if user_input is not None:
            selection = user_input[CONF_DEVICE_ID]
            try:
                manager.get(selection)
            except KeyError as error:  # The selector constrains this value.
                raise ValueError(selection) from error
            self._logical_device_id = selection
            self._selected_proxy_id = None
            self._rebind_proxy_id = None
            return await self.async_step_device()
        device_labels = self._logical_device_labels()
        logical_devices = sorted(
            manager.logical_devices,
            key=lambda device: (
                device_labels[device.id].casefold(),
                device_labels[device.id],
                device.id,
            ),
        )
        if not logical_devices:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="select_device",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_DEVICE_ID,
                        default=logical_devices[0].id,
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(
                                    value=device.id,
                                    label=device_labels[device.id],
                                )
                                for device in logical_devices
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose an operation scoped to one logical device."""
        if self._logical_device_id is None:
            return await self.async_step_init()
        manager = self.config_entry.runtime_data
        actions = {
            ACTION_EDIT_DEVICE_DETAILS: "Edit device details",
            ACTION_CREATE_PROXY: "Create new Proxied Entity",
        }
        if any(
            proxy.logical_device_id == self._logical_device_id
            for proxy in manager.proxies
        ):
            actions[ACTION_MODIFY_PROXY] = "Modify existing Entity"
        if user_input is not None:
            step = {
                ACTION_EDIT_DEVICE_DETAILS: self.async_step_edit_device_details,
                ACTION_CREATE_PROXY: self.async_step_create_proxy,
                ACTION_MODIFY_PROXY: self.async_step_select_proxy,
            }.get(user_input[CONF_ACTION])
            if step is None:  # The selector constrains this value.
                raise ValueError(user_input[CONF_ACTION])
            return await step()
        return self.async_show_form(
            step_id="device",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ACTION): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=value, label=label)
                                for value, label in actions.items()
                            ],
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_edit_device_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit descriptive metadata for the selected logical device."""
        if self._logical_device_id is None:
            return await self.async_step_init()
        manager = self.config_entry.runtime_data
        if user_input is not None:
            manager.update_details(
                self._logical_device_id,
                LogicalDeviceDetails(
                    manufacturer=self._normalized_required_detail(
                        user_input[CONF_MANUFACTURER], INTEGRATION_NAME
                    ),
                    model=self._normalized_required_detail(
                        user_input[CONF_MODEL], MODEL
                    ),
                    model_id=self._normalized_optional_detail(
                        user_input.get(CONF_MODEL_ID)
                    ),
                    hardware_version=self._normalized_optional_detail(
                        user_input.get(CONF_HARDWARE_VERSION)
                    ),
                    software_version=self._normalized_optional_detail(
                        user_input.get(CONF_SOFTWARE_VERSION)
                    ),
                    serial_number=self._normalized_optional_detail(
                        user_input.get(CONF_SERIAL_NUMBER)
                    ),
                ),
            )
            return self.async_create_entry(data={})
        details = manager.get_details(self._logical_device_id)
        fields: dict[probatio.Marker, selector.TextSelector] = {
            probatio.Required(
                CONF_MANUFACTURER, default=details.manufacturer
            ): selector.TextSelector(),
            probatio.Required(
                CONF_MODEL, default=details.model
            ): selector.TextSelector(),
        }
        for key, value in (
            (CONF_MODEL_ID, details.model_id),
            (CONF_HARDWARE_VERSION, details.hardware_version),
            (CONF_SOFTWARE_VERSION, details.software_version),
            (CONF_SERIAL_NUMBER, details.serial_number),
        ):
            marker = (
                probatio.Optional(key, default=value)
                if value is not None
                else probatio.Optional(key)
            )
            fields[marker] = selector.TextSelector()
        return self.async_show_form(
            step_id="edit_device_details",
            data_schema=probatio.Schema(fields),
        )

    @staticmethod
    def _normalized_required_detail(value: object, default: str) -> str:
        """Normalize a required detail, restoring its integration default if blank."""
        normalized = str(value).strip()
        return normalized or default

    @staticmethod
    def _normalized_optional_detail(value: object | None) -> str | None:
        """Normalize an optional detail, treating blank text as absent."""
        if value is None:
            return None
        return str(value).strip() or None

    async def async_step_create_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a proxy backed by an existing Home Assistant entity."""
        if self._logical_device_id is None:
            return await self.async_step_init()
        errors: dict[str, str] = {}
        if user_input is not None:
            backing_entity_id = user_input[CONF_BACKING_ENTITY_ID]
            running_total = bool(user_input.get(CONF_RUNNING_TOTAL, False))
            platform = self._proxy_platform(backing_entity_id)
            registry_entry = er.async_get(self.hass).async_get(backing_entity_id)
            running_total_unit = (
                cumulative_unit(self.hass, backing_entity_id)
                if running_total and platform == "sensor"
                else None
            )
            if (
                platform is None
                or (
                    registry_entry is None
                    and self.hass.states.get(backing_entity_id) is None
                )
                or (registry_entry is not None and registry_entry.platform == DOMAIN)
            ):
                errors["base"] = "invalid_backing_entity"
            elif running_total and running_total_unit is None:
                errors["base"] = "invalid_running_total_backing"
            else:
                await self.config_entry.runtime_data.async_create_proxy(
                    self._logical_device_id,
                    platform=platform,
                    backing_entity_id=backing_entity_id,
                    backing_entity_registry_id=(
                        registry_entry.id if registry_entry is not None else None
                    ),
                    running_total_unit=running_total_unit,
                )
                self.hass.config_entries.async_schedule_reload(
                    self.config_entry.entry_id
                )
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="create_proxy",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_BACKING_ENTITY_ID): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain=list(SUPPORTED_PROXY_DOMAINS)
                        )
                    ),
                    probatio.Optional(
                        CONF_RUNNING_TOTAL, default=False
                    ): selector.BooleanSelector(),
                }
            ),
            errors=errors,
        )

    async def async_step_create(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create an unassigned logical device with a generic native name."""
        await self.config_entry.runtime_data.async_create()
        return self.async_create_entry(data={})

    async def async_step_rebind_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Begin changing the selected proxy's backing source."""
        if self._selected_proxy_id is None:
            return await self.async_step_select_proxy()
        self._rebind_proxy_id = self._selected_proxy_id
        return await self.async_step_rebind_proxy_source(user_input)

    async def async_step_select_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select a proxy entity to modify."""
        if self._logical_device_id is None:
            return await self.async_step_init()
        if user_input is not None:
            proxy = self.config_entry.runtime_data.get_proxy(user_input[CONF_PROXY_ID])
            if proxy.logical_device_id != self._logical_device_id:
                raise ValueError(proxy.id)
            self._selected_proxy_id = proxy.id
            self._rebind_proxy_id = None
            return await self.async_step_proxy()
        return self.async_show_form(
            step_id="select_proxy",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_PROXY_ID): self._proxy_selector()}
            ),
        )

    async def async_step_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how to modify the selected proxy entity."""
        if self._selected_proxy_id is None:
            return await self.async_step_select_proxy()
        proxy = self.config_entry.runtime_data.get_proxy(self._selected_proxy_id)
        actions = {
            ACTION_REBIND_PROXY: (
                "Change backing entity" if proxy.bound else "Connect backing entity"
            ),
        }
        if proxy.bound:
            actions[ACTION_UNBIND_PROXY] = "Disconnect backing entity"
        actions[ACTION_DELETE_PROXY] = "Delete Proxied Entity"
        if user_input is not None:
            step = {
                ACTION_REBIND_PROXY: self.async_step_rebind_proxy,
                ACTION_UNBIND_PROXY: self.async_step_unbind_proxy,
                ACTION_DELETE_PROXY: self.async_step_delete_proxy,
            }.get(user_input[CONF_ACTION])
            if step is None or user_input[CONF_ACTION] not in actions:
                # The selector constrains this value.
                raise ValueError(user_input[CONF_ACTION])
            return await step()
        return self.async_show_form(
            step_id="proxy",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ACTION): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=value, label=label)
                                for value, label in actions.items()
                            ],
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_unbind_proxy(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Disconnect the selected proxy from its backing entity."""
        if self._selected_proxy_id is None:
            return await self.async_step_select_proxy()
        manager = self.config_entry.runtime_data
        proxy = manager.get_proxy(self._selected_proxy_id)
        if proxy.logical_device_id != self._logical_device_id:
            raise ValueError(proxy.id)
        await manager.async_unbind_proxy(proxy.id)
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_create_entry(data={})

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
            elif proxy.running_total_unit is not None and not self._can_run_total(
                backing_entity_id, proxy.running_total_unit
            ):
                errors["base"] = "invalid_running_total_backing"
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

    async def async_step_delete_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete a proxy after explicit confirmation."""
        if self._selected_proxy_id is None:
            return await self.async_step_select_proxy()
        proxy = self.config_entry.runtime_data.get_proxy(self._selected_proxy_id)
        if proxy.logical_device_id != self._logical_device_id:
            raise ValueError(proxy.id)
        if user_input is not None:
            await self.config_entry.runtime_data.async_delete_proxy(proxy.id)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="delete_proxy",
            data_schema=probatio.Schema({}),
            description_placeholders={
                "warning": "This removes the proxy entity but not its backing entity."
            },
        )

    def _proxy_selector(self) -> selector.SelectSelector:
        """Return a selector containing proxies for the selected logical device."""
        manager = self.config_entry.runtime_data
        proxy_names = {
            proxy.id: manager.get_proxy_name(proxy.id) for proxy in manager.proxies
        }
        proxies = sorted(
            (
                proxy
                for proxy in manager.proxies
                if proxy.logical_device_id == self._logical_device_id
            ),
            key=lambda proxy: (
                proxy_names[proxy.id].casefold(),
                proxy_names[proxy.id],
                proxy.id,
            ),
        )
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(
                        value=proxy.id,
                        label=proxy_names[proxy.id],
                    )
                    for proxy in proxies
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    def _logical_device_labels(self) -> dict[str, str]:
        """Resolve area-qualified labels from Home Assistant's registries."""
        manager = self.config_entry.runtime_data
        labels: dict[str, str] = {}
        for logical_device in manager.logical_devices:
            name = manager.get_name(logical_device.id)
            area_name = manager.get_area_name(logical_device.id)
            labels[logical_device.id] = (
                f"{name} ({area_name})" if area_name is not None else name
            )
        return labels

    def _can_run_total(self, entity_id: str, unit: str) -> bool:
        """Return whether a running total in unit can continue from entity_id."""
        backing_unit = cumulative_unit(self.hass, entity_id)
        return backing_unit is not None and units_compatible(backing_unit, unit)

    @staticmethod
    def _proxy_platform(entity_id: str) -> ProxyPlatform | None:
        """Return the supported proxy platform for an entity ID."""
        domain = entity_id.partition(".")[0]
        for platform in SUPPORTED_PROXY_DOMAINS:
            if domain == platform:
                return platform
        return None
