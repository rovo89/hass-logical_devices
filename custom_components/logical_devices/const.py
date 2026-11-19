"""Constants for Logical Devices."""

from typing import Final

DOMAIN: Final = "logical_devices"
INTEGRATION_NAME: Final = "Logical Devices"
MANUFACTURER: Final = "Logical Devices"
MODEL: Final = "Logical Device"

CONF_ACTION: Final = "action"
CONF_AREA_ID: Final = "area_id"
CONF_BACKING_ENTITY_ID: Final = "backing_entity_id"
CONF_DEVICE_ID: Final = "device_id"
CONF_NAME: Final = "name"
CONF_PROXY_ID: Final = "proxy_id"

ACTION_CREATE: Final = "create"
ACTION_CREATE_PROXY: Final = "create_proxy"
ACTION_DELETE: Final = "delete"
ACTION_DELETE_PROXY: Final = "delete_proxy"
ACTION_REBIND_PROXY: Final = "rebind_proxy"
ACTION_RENAME: Final = "rename"
ACTION_RENAME_PROXY: Final = "rename_proxy"
