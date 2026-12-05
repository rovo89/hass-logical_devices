"""Constants for Logical Devices."""

from typing import Final

DOMAIN: Final = "logical_devices"
INTEGRATION_NAME: Final = "Logical Devices"
MANUFACTURER: Final = "Logical Devices"
MODEL: Final = "Logical Device"

# Sent through Home Assistant's dispatcher after every saved definition change and
# after a config entry reload has finished.
SIGNAL_UPDATED: Final = f"{DOMAIN}_updated"

CONF_ACTION: Final = "action"
CONF_BACKING_ENTITY_ID: Final = "backing_entity_id"
CONF_DEVICE_ID: Final = "device_id"
CONF_PROXY_ID: Final = "proxy_id"
CONF_RUNNING_TOTAL: Final = "running_total"

ACTION_CREATE: Final = "create"
ACTION_CREATE_PROXY: Final = "create_proxy"
ACTION_DELETE_PROXY: Final = "delete_proxy"
ACTION_EDIT_DEVICE_DETAILS: Final = "edit_device_details"
ACTION_MODIFY: Final = "modify"
ACTION_MODIFY_PROXY: Final = "modify_proxy"
ACTION_REBIND_PROXY: Final = "rebind_proxy"
ACTION_UNBIND_PROXY: Final = "unbind_proxy"

CONF_HARDWARE_VERSION: Final = "hardware_version"
CONF_MANUFACTURER: Final = "manufacturer"
CONF_MODEL: Final = "model"
CONF_MODEL_ID: Final = "model_id"
CONF_SERIAL_NUMBER: Final = "serial_number"
CONF_SOFTWARE_VERSION: Final = "software_version"
