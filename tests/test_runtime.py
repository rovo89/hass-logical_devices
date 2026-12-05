"""Integration tests using Home Assistant's real config-entry runtime."""

from homeassistant.components.number import ATTR_MAX, ATTR_MIN, ATTR_STEP
from homeassistant.components.sensor import ATTR_OPTIONS, ATTR_STATE_CLASS
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_MODE,
    ATTR_UNIT_OF_MEASUREMENT,
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from pytest_homeassistant.common import MockConfigEntry

from custom_components.logical_devices.const import DOMAIN
from custom_components.logical_devices.manager import STORAGE_VERSION
from custom_components.logical_devices.models import (
    IntegrationData,
    LogicalDevice,
    ProxyDefinition,
    StoredValue,
)

CONFIG_ENTRY_ID = "runtime-test-entry"
LOGICAL_DEVICE_ID = "water-pump"
SENSOR_PROXY_ID = "voltage-proxy"
ENUM_SENSOR_PROXY_ID = "charge-state-proxy"
BINARY_SENSOR_PROXY_ID = "running-proxy"
NUMBER_PROXY_ID = "level-proxy"
SWITCH_PROXY_ID = "power-proxy"
NUMBER_MAX_VALUE = 10
NUMBER_UPDATED_VALUE = 7


def _register_logical_device(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    name: str,
) -> None:
    """Create the Home Assistant-owned logical-device metadata."""
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, LOGICAL_DEVICE_ID)},
        name=name,
    )


async def _async_set_running_backing_state(
    hass: HomeAssistant,
    entity_id: str,
    state: str,
) -> None:
    """Set and flush the backing binary sensor's state."""
    hass.states.async_set(entity_id, state, {ATTR_DEVICE_CLASS: "running"})
    await hass.async_block_till_done()


async def _async_set_switch_backing_state(
    hass: HomeAssistant,
    entity_id: str,
    state: str,
) -> None:
    """Set and flush the backing switch's state."""
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


def _assert_proxy_registered(
    hass: HomeAssistant,
    *,
    platform: Platform,
    proxy_id: str,
    original_name: str,
    config_entry_id: str,
) -> str:
    """Assert registry identity and logical-device association."""
    entity_registry = er.async_get(hass)
    proxy_entity_id = entity_registry.async_get_entity_id(
        platform,
        DOMAIN,
        proxy_id,
    )
    assert proxy_entity_id is not None
    registry_entry = entity_registry.async_get(proxy_entity_id)
    assert registry_entry is not None
    assert registry_entry.unique_id == proxy_id
    assert registry_entry.original_name == original_name

    logical_device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, LOGICAL_DEVICE_ID),
        config_entry_id,
    )
    assert logical_device is not None
    assert logical_device.name == "Water Pump"
    assert registry_entry.device_id == logical_device.id
    return proxy_entity_id


async def test_sensor_proxy_survives_real_config_entry_reload(
    hass: HomeAssistant,
) -> None:
    """A persisted sensor loads, tracks state, and preserves identity on reload."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="sensor",
                backing_entity_id="sensor.backing_voltage",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    hass.states.async_set(
        "sensor.backing_voltage",
        "118.27",
        {
            ATTR_DEVICE_CLASS: "voltage",
            ATTR_UNIT_OF_MEASUREMENT: "V",
        },
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)
    _register_logical_device(hass, entry, "Water Pump")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    proxy_entity_id = _assert_proxy_registered(
        hass,
        platform=Platform.SENSOR,
        proxy_id=SENSOR_PROXY_ID,
        original_name="Backing Voltage",
        config_entry_id=entry.entry_id,
    )

    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert proxy_state.state == "118.27"
    assert proxy_state.attributes[ATTR_DEVICE_CLASS] == "voltage"
    assert proxy_state.attributes[ATTR_UNIT_OF_MEASUREMENT] == "V"

    hass.states.async_set(
        "sensor.backing_voltage",
        "119.05",
        {
            ATTR_DEVICE_CLASS: "voltage",
            ATTR_UNIT_OF_MEASUREMENT: "V",
        },
    )
    await hass.async_block_till_done()
    updated_state = hass.states.get(proxy_entity_id)
    assert updated_state is not None
    assert updated_state.state == "119.05"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    unloaded_state = hass.states.get(proxy_entity_id)
    assert unloaded_state is not None
    assert unloaded_state.state == STATE_UNAVAILABLE
    assert unloaded_state.attributes["restored"] is True

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        er.async_get(hass).async_get_entity_id(
            Platform.SENSOR,
            DOMAIN,
            SENSOR_PROXY_ID,
        )
        == proxy_entity_id
    )
    reloaded_state = hass.states.get(proxy_entity_id)
    assert reloaded_state is not None
    assert reloaded_state.state == "119.05"


async def test_binary_sensor_proxy_survives_real_config_entry_reload(
    hass: HomeAssistant,
) -> None:
    """A binary sensor mirrors metadata and resumes tracking after reload."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=BINARY_SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="binary_sensor",
                backing_entity_id="binary_sensor.backing_running",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    backing_entity_id = "binary_sensor.backing_running"
    await _async_set_running_backing_state(hass, backing_entity_id, STATE_ON)

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)
    _register_logical_device(hass, entry, "Water Pump")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    proxy_entity_id = _assert_proxy_registered(
        hass,
        platform=Platform.BINARY_SENSOR,
        proxy_id=BINARY_SENSOR_PROXY_ID,
        original_name="Backing Running",
        config_entry_id=entry.entry_id,
    )

    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert proxy_state.state == STATE_ON
    assert proxy_state.attributes[ATTR_DEVICE_CLASS] == "running"

    await _async_set_running_backing_state(hass, backing_entity_id, STATE_OFF)
    off_state = hass.states.get(proxy_entity_id)
    assert off_state is not None
    assert off_state.state == STATE_OFF

    await _async_set_running_backing_state(
        hass,
        backing_entity_id,
        STATE_UNAVAILABLE,
    )
    unavailable_state = hass.states.get(proxy_entity_id)
    assert unavailable_state is not None
    assert unavailable_state.state == STATE_UNAVAILABLE

    await _async_set_running_backing_state(hass, backing_entity_id, STATE_ON)
    hass.states.async_remove(backing_entity_id)
    await hass.async_block_till_done()
    missing_state = hass.states.get(proxy_entity_id)
    assert missing_state is not None
    assert missing_state.state == STATE_UNAVAILABLE

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        er.async_get(hass).async_get_entity_id(
            Platform.BINARY_SENSOR,
            DOMAIN,
            BINARY_SENSOR_PROXY_ID,
        )
        == proxy_entity_id
    )
    reloaded_missing_state = hass.states.get(proxy_entity_id)
    assert reloaded_missing_state is not None
    assert reloaded_missing_state.state == STATE_UNAVAILABLE

    proxy_state_changes: list[Event[EventStateChangedData]] = []

    @callback
    def _capture_proxy_change(event: Event[EventStateChangedData]) -> None:
        if event.data["entity_id"] == proxy_entity_id:
            proxy_state_changes.append(event)

    remove_listener = hass.bus.async_listen(
        EVENT_STATE_CHANGED,
        _capture_proxy_change,
    )
    await _async_set_running_backing_state(hass, backing_entity_id, STATE_ON)
    remove_listener()

    resumed_state = hass.states.get(proxy_entity_id)
    assert resumed_state is not None
    assert resumed_state.state == STATE_ON
    assert len(proxy_state_changes) == 1


async def test_number_proxy_survives_real_config_entry_reload(
    hass: HomeAssistant,
) -> None:
    """A persisted number mirrors capabilities and preserves identity on reload."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=NUMBER_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="number",
                backing_entity_id="number.backing_level",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    backing_entity_id = "number.backing_level"
    hass.states.async_set(
        backing_entity_id,
        "1",
        {
            ATTR_MIN: 1,
            ATTR_MAX: NUMBER_MAX_VALUE,
            ATTR_STEP: 1,
            ATTR_MODE: "slider",
        },
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)
    _register_logical_device(hass, entry, "Water Pump")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    proxy_entity_id = _assert_proxy_registered(
        hass,
        platform=Platform.NUMBER,
        proxy_id=NUMBER_PROXY_ID,
        original_name="Backing Level",
        config_entry_id=entry.entry_id,
    )
    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert float(proxy_state.state) == 1
    assert proxy_state.attributes[ATTR_MIN] == 1
    assert proxy_state.attributes[ATTR_MAX] == NUMBER_MAX_VALUE
    assert proxy_state.attributes[ATTR_STEP] == 1
    assert proxy_state.attributes[ATTR_MODE] == "slider"

    hass.states.async_set(
        backing_entity_id,
        str(NUMBER_UPDATED_VALUE),
        {
            ATTR_MIN: 1,
            ATTR_MAX: NUMBER_MAX_VALUE,
            ATTR_STEP: 1,
            ATTR_MODE: "slider",
        },
    )
    await hass.async_block_till_done()
    updated_state = hass.states.get(proxy_entity_id)
    assert updated_state is not None
    assert float(updated_state.state) == NUMBER_UPDATED_VALUE

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        er.async_get(hass).async_get_entity_id(
            Platform.NUMBER,
            DOMAIN,
            NUMBER_PROXY_ID,
        )
        == proxy_entity_id
    )
    reloaded_state = hass.states.get(proxy_entity_id)
    assert reloaded_state is not None
    assert float(reloaded_state.state) == NUMBER_UPDATED_VALUE


async def test_switch_proxy_survives_real_config_entry_reload(
    hass: HomeAssistant,
) -> None:
    """A switch mirrors state and resumes tracking after a real reload."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=SWITCH_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="switch",
                backing_entity_id="switch.backing_power",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    backing_entity_id = "switch.backing_power"
    await _async_set_switch_backing_state(hass, backing_entity_id, STATE_OFF)

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)
    _register_logical_device(hass, entry, "Water Pump")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    proxy_entity_id = _assert_proxy_registered(
        hass,
        platform=Platform.SWITCH,
        proxy_id=SWITCH_PROXY_ID,
        original_name="Backing Power",
        config_entry_id=entry.entry_id,
    )
    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert proxy_state.state == STATE_OFF

    await _async_set_switch_backing_state(hass, backing_entity_id, STATE_ON)
    on_state = hass.states.get(proxy_entity_id)
    assert on_state is not None
    assert on_state.state == STATE_ON

    await _async_set_switch_backing_state(
        hass,
        backing_entity_id,
        STATE_UNAVAILABLE,
    )
    unavailable_state = hass.states.get(proxy_entity_id)
    assert unavailable_state is not None
    assert unavailable_state.state == STATE_UNAVAILABLE

    await _async_set_switch_backing_state(hass, backing_entity_id, STATE_OFF)
    hass.states.async_remove(backing_entity_id)
    await hass.async_block_till_done()
    missing_state = hass.states.get(proxy_entity_id)
    assert missing_state is not None
    assert missing_state.state == STATE_UNAVAILABLE

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (
        er.async_get(hass).async_get_entity_id(
            Platform.SWITCH,
            DOMAIN,
            SWITCH_PROXY_ID,
        )
        == proxy_entity_id
    )
    reloaded_missing_state = hass.states.get(proxy_entity_id)
    assert reloaded_missing_state is not None
    assert reloaded_missing_state.state == STATE_UNAVAILABLE

    proxy_state_changes: list[Event[EventStateChangedData]] = []

    @callback
    def _capture_proxy_change(event: Event[EventStateChangedData]) -> None:
        if event.data["entity_id"] == proxy_entity_id:
            proxy_state_changes.append(event)

    remove_listener = hass.bus.async_listen(
        EVENT_STATE_CHANGED,
        _capture_proxy_change,
    )
    await _async_set_switch_backing_state(hass, backing_entity_id, STATE_ON)
    remove_listener()

    resumed_state = hass.states.get(proxy_entity_id)
    assert resumed_state is not None
    assert resumed_state.state == STATE_ON
    assert len(proxy_state_changes) == 1


async def test_enum_sensor_proxy_publishes_backing_options(
    hass: HomeAssistant,
) -> None:
    """An enum proxy publishes the backing choices through the real runtime."""
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=ENUM_SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="sensor",
                backing_entity_id="sensor.backing_charge_state",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())

    backing_options = ["bulk", "absorption", "float"]
    hass.states.async_set(
        "sensor.backing_charge_state",
        "bulk",
        {
            ATTR_DEVICE_CLASS: "enum",
            ATTR_OPTIONS: backing_options,
        },
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    proxy_entity_id = er.async_get(hass).async_get_entity_id(
        Platform.SENSOR,
        DOMAIN,
        ENUM_SENSOR_PROXY_ID,
    )
    assert proxy_entity_id is not None
    proxy_state = hass.states.get(proxy_entity_id)
    assert proxy_state is not None
    assert proxy_state.state == "bulk"
    assert proxy_state.attributes[ATTR_DEVICE_CLASS] == "enum"
    assert proxy_state.attributes[ATTR_OPTIONS] == backing_options


async def test_proxies_without_backing_state_keep_recorded_metadata(
    hass: HomeAssistant,
) -> None:
    """Disconnected or stateless proxies keep their backing's recorded metadata.

    Like any unavailable entity, they keep device class, unit, and state class,
    so icons and history graphs do not change while no source is connected.
    """
    entities = er.async_get(hass)
    power = entities.async_get_or_create(
        "sensor",
        "test",
        "power",
        capabilities={ATTR_STATE_CLASS: "measurement"},
        original_device_class="power",
        unit_of_measurement="W",
    )
    running = entities.async_get_or_create(
        "binary_sensor", "test", "running", original_device_class="running"
    )
    voltage = entities.async_get_or_create(
        "sensor",
        "test",
        "voltage",
        capabilities={ATTR_STATE_CLASS: "measurement"},
        original_device_class="voltage",
        unit_of_measurement="V",
    )
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="sensor",
                backing_entity_id=power.entity_id,
                backing_entity_registry_id=power.id,
                bound=False,
            ),
            ProxyDefinition(
                id=BINARY_SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="binary_sensor",
                backing_entity_id=running.entity_id,
                backing_entity_registry_id=running.id,
                bound=False,
            ),
            ProxyDefinition(
                id=ENUM_SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="sensor",
                backing_entity_id=voltage.entity_id,
                backing_entity_registry_id=voltage.id,
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())
    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def proxy_state(platform: Platform, proxy_id: str) -> State:
        proxy_entity_id = entities.async_get_entity_id(platform, DOMAIN, proxy_id)
        assert proxy_entity_id is not None
        state = hass.states.get(proxy_entity_id)
        assert state is not None
        return state

    disconnected = proxy_state(Platform.SENSOR, SENSOR_PROXY_ID)
    assert disconnected.state == STATE_UNAVAILABLE
    assert disconnected.attributes[ATTR_DEVICE_CLASS] == "power"
    assert disconnected.attributes[ATTR_UNIT_OF_MEASUREMENT] == "W"
    assert disconnected.attributes[ATTR_STATE_CLASS] == "measurement"
    disconnected_binary = proxy_state(Platform.BINARY_SENSOR, BINARY_SENSOR_PROXY_ID)
    assert disconnected_binary.state == STATE_UNAVAILABLE
    assert disconnected_binary.attributes[ATTR_DEVICE_CLASS] == "running"

    waiting = proxy_state(Platform.SENSOR, ENUM_SENSOR_PROXY_ID)
    assert waiting.state == STATE_UNAVAILABLE
    assert waiting.attributes[ATTR_UNIT_OF_MEASUREMENT] == "V"

    hass.states.async_set(
        voltage.entity_id,
        "230.5",
        {ATTR_DEVICE_CLASS: "voltage", ATTR_UNIT_OF_MEASUREMENT: "mV"},
    )
    await hass.async_block_till_done()
    live = proxy_state(Platform.SENSOR, ENUM_SENSOR_PROXY_ID)
    assert live.state == "230.5"
    assert live.attributes[ATTR_UNIT_OF_MEASUREMENT] == "mV"
    assert ATTR_STATE_CLASS not in live.attributes


async def test_unknown_numeric_backing_state_is_unknown(hass: HomeAssistant) -> None:
    """A numeric backing sensor without a value yet makes the proxy unknown.

    Passing the text "unknown" on as the value of a numeric sensor fails.
    """
    attributes = {
        ATTR_DEVICE_CLASS: "power",
        ATTR_STATE_CLASS: "measurement",
        ATTR_UNIT_OF_MEASUREMENT: "W",
    }
    hass.states.async_set("sensor.backing_power", "12", attributes)
    persisted = IntegrationData(
        logical_devices=(LogicalDevice(id=LOGICAL_DEVICE_ID),),
        proxies=(
            ProxyDefinition(
                id=SENSOR_PROXY_ID,
                logical_device_id=LOGICAL_DEVICE_ID,
                platform="sensor",
                backing_entity_id="sensor.backing_power",
            ),
        ),
    )
    store = Store[dict[str, list[dict[str, StoredValue]]]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{CONFIG_ENTRY_ID}",
    )
    await store.async_save(persisted.as_dict())
    entry = MockConfigEntry(
        data={},
        domain=DOMAIN,
        source="user",
        title="Logical Devices",
        unique_id=DOMAIN,
        entry_id=CONFIG_ENTRY_ID,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    proxy_entity_id = er.async_get(hass).async_get_entity_id(
        Platform.SENSOR, DOMAIN, SENSOR_PROXY_ID
    )
    assert proxy_entity_id is not None

    for backing_value, proxy_value in (("unknown", "unknown"), ("15", "15")):
        hass.states.async_set("sensor.backing_power", backing_value, attributes)
        await hass.async_block_till_done()
        state = hass.states.get(proxy_entity_id)
        assert state is not None
        assert state.state == proxy_value
