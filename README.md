<p align="center">
  <img src="custom_components/logical_devices/brand/icon@2x.png" width="256" alt="Logical Devices logo">
</p>

# Logical Devices

Logical Devices is a custom integration for [Home Assistant](https://www.home-assistant.io/)
that creates stable, user-defined devices composed of proxy entities backed by
existing Home Assistant entities.

Repository: <https://forgejo.goldenranch.app/sarah/hass-logical_devices>

> [!WARNING]
> Logical Devices is in early development. The storage model and logical-device
> management foundation, all three initial proxy platforms, and proxy CRUD exist,
> but backing-device labeling and public distribution are intentionally deferred
> during dogfooding. Do not install this repository on a production Home Assistant
> instance unless you are prepared to test incomplete software and recover from
> breaking changes.

## Why Logical Devices?

Home Assistant entities usually inherit their organization from the integration and
device that originally provided them. That is accurate from a hardware or integration
perspective, but it does not always match how a system is understood and used.

Consider an off-grid water system:

- A smart plug provides the pump relay and power measurement.
- An ESP32 provides flow, pressure, and tank-level measurements.
- The ESP32's entities logically belong to both the pump and the tank.

Logical Devices adds an abstraction layer without modifying either backing
integration:

```mermaid
flowchart LR
    subgraph pump["Logical Device: Water Pump"]
        pump_switch["switch.water_pump"]
        pump_power["sensor.water_pump_power"]
        pump_flow["sensor.water_pump_flow"]
        pump_pressure["sensor.water_pump_output_pressure"]
    end

    subgraph tank["Logical Device: Water Tank"]
        tank_level["sensor.water_tank_level"]
    end

    subgraph sonoff["Backing Device: Sonoff S31"]
        sonoff_relay["switch.sonoff_s31_relay"]
        sonoff_power["sensor.sonoff_s31_power"]
    end

    subgraph esp32["Backing Device: ESP32"]
        esp32_flow["sensor.esp32_flow_rate"]
        esp32_pressure["sensor.esp32_output_pressure"]
        esp32_level["sensor.esp32_tank_level"]
    end

    pump_switch -->|backed by| sonoff_relay
    pump_power -->|backed by| sonoff_power
    pump_flow -->|backed by| esp32_flow
    pump_pressure -->|backed by| esp32_pressure
    tank_level -->|backed by| esp32_level
```

Automations, dashboards, and scripts can use the stable logical entities. If the
smart plug is replaced later, `switch.water_pump` can be rebound to the replacement
relay without changing the logical switch's identity.

## Inspiration and Prior Art

Logical Devices was directly inspired by the separation between **Things** and
**Equipment** in [openHAB](https://www.openhab.org/).

openHAB distinguishes the integration-facing source of capabilities from the model
users interact with:

- [Things](https://www.openhab.org/docs/concepts/things) represent devices, services,
  or other managed sources supplied by bindings. Things expose functionality through
  channels.
- [Items](https://www.openhab.org/docs/concepts/items.html) form the application-facing
  virtual layer used by user interfaces, rules, and persistence.
- The [semantic model](https://www.openhab.org/docs/tutorial/model) organizes Items as
  locations, equipment, and points. One Equipment can represent a real-world concept
  assembled from several Things—for example, a computer whose power control,
  connectivity, and energy measurement come from different integrations.

That distinction between the integration topology and the user's logical model is the
key idea behind this project. Logical Devices brings a focused version of it to Home
Assistant: backing entities remain attached to their original integrations and
devices, while stable proxy entities are grouped into logical devices that reflect
how the user understands the system.

Logical Devices is not a port of openHAB's semantic model. Home Assistant has its own
device, entity, area, label, and registry concepts, and this integration is designed
around those native APIs. In particular, each proxy remains an ordinary Home
Assistant entity with one backing source, and each logical device is an ordinary
Home Assistant device-registry entry.

The design was also informed by existing Home Assistant community projects:

- [Device Tools](https://github.com/eulemitkeule/device-tools), which can create,
  reorganize, and merge Home Assistant devices and entities
- [Virtual Devices](https://github.com/kuba2k2/hassio-virtual-devices), which creates
  programmable software-defined devices and entities
- [Virtual Components](https://github.com/twrecked/hass-virtual), which provides
  virtual entities primarily for testing and simulation
- [Home Activity Manager](https://github.com/PacmanForever/home_activity_manager),
  which models non-smart appliances using existing sensors and controls

Those projects solve adjacent problems and helped clarify this project's narrower
ownership model. Logical Devices does not move or modify backing entities. It owns a
separate proxy layer whose identities remain stable while their backing sources can
change.

## Core Model

Logical Devices uses four specific terms:

- **Logical Device**: A user-defined Home Assistant device owned by this integration.
- **Proxy Entity**: An entity owned by this integration that mirrors and delegates to
  one backing entity.
- **Backing Entity**: An existing Home Assistant entity that supplies a proxy's state
  and behavior.
- **Backing Device**: The Home Assistant device associated with a backing entity, if
  one exists.

The relationship is always entity-based:

```mermaid
flowchart LR
    logical_device["Logical Device"]
    proxy_a["Proxy Entity A"]
    proxy_b["Proxy Entity B"]
    proxy_c["Proxy Entity C"]
    backing_a["Backing Entity A"]
    backing_b["Backing Entity B"]
    backing_c["Backing Entity C"]

    logical_device -->|owns| proxy_a
    logical_device -->|owns| proxy_b
    logical_device -->|owns| proxy_c
    proxy_a -->|backed by| backing_a
    proxy_b -->|backed by| backing_b
    proxy_c -->|backed by| backing_c
```

Backing devices are never imported, moved, assigned to logical devices, or otherwise
taken over by this integration. They remain fully owned by their original
integrations.

This model intentionally supports:

- Proxies backed by entities from several different devices
- Entities from one backing device distributed across several logical devices
- Several proxies referencing the same backing entity
- Backing entities that have no associated Home Assistant device
- Rebinding a proxy while preserving its identity

Proxy-to-proxy mappings are rejected in the MVP to prevent dependency cycles.

## Derived, Aggregated, and Calculated Entities

Logical Devices intentionally gives each Proxy Entity exactly one Backing Entity. To
add a value derived from multiple entities, first create an appropriate Home
Assistant helper and then use that helper entity as the proxy's Backing Entity.

For example, to add an average-temperature entity named `Bar` to a Logical Device
named `Foo`:

1. In Home Assistant, create a helper that calculates the desired value from its
   source entities.
2. Name the helper `(Backing) Foo Bar`.
3. In the Logical Devices configuration, create `Bar` on `Foo` and select the helper
   entity as its Backing Entity.
4. Open the helper entity's settings and turn off **Visible**. Do not turn off
   **Enabled**; a disabled helper cannot supply state to the Proxy Entity.

The recommended helper naming scheme is:

```text
(Backing) <Logical Device name> <Proxy Entity name>
```

The `(Backing)` prefix distinguishes the implementation-facing helper from the
stable Proxy Entity intended for dashboards, automations, and scripts. The helper is
an ordinary Home Assistant entity and is not owned by the Logical Device. Hiding it
keeps it out of Home Assistant's automatically generated UI while it continues to
update and remains searchable in entity selectors. Deleting the Proxy Entity or
Logical Device does not delete or modify the helper.

## Planned MVP

The MVP will provide:

- UI-based logical-device creation, rename, area assignment, and deletion
- UI-based proxy creation, rename, source rebinding, and deletion
- Stable logical-device and proxy identities across restarts and renames
- Runtime changes without requiring a Home Assistant restart
- Event-driven state synchronization
- Availability handling for missing and unavailable backing entities
- Automatic backing-device labeling for dashboard filtering
- Automated lifecycle, registry, synchronization, and reconciliation tests

Initial proxy platforms:

- Sensor
- Binary sensor
- Switch, including `turn_on` and `turn_off` delegation

Potential later platforms include number, select, button, light, fan, cover, and
climate.

The MVP will not include computed entities, expression engines, automatic device
imports, multi-source fallbacks, or a separate database.

## Automatic Backing-Device Labels

This feature remains part of the planned MVP but is currently deferred.

When a backing device supplies at least one entity used by a proxy, Logical Devices
will apply this Home Assistant label:

- Name: `Logical Device Backing Device`
- Slug: `logical_device_backing_device`

The label makes backing devices easy to filter from selected Home Assistant overview
pages. It does not hide, disable, move, or reassign those devices.

Logical Devices owns this label. It will derive the required labeled-device set from
the current proxy assignments, preserve unrelated labels, and remove its label after
the final reference to a backing device disappears.

## Current Status

Implemented:

- Custom-integration and singleton config-entry scaffolding
- Local transparent integration branding at standard and high-DPI resolutions
- Versioned Home Assistant storage models
- Stable logical-device definitions
- Logical-device entries in Home Assistant's device registry
- Native logical-device create, rename/move, and delete flow
- Stable persistent proxy definitions
- Manager-level proxy create, lookup, rename, rebind, and delete operations
- Cascading proxy-definition, live-entity, and entity-registry cleanup with
  logical-device deletion
- Registry-aware backing entity resolution, rename tracking, state subscriptions,
  rebinding, and idempotent cleanup
- Live sensor proxies with stable identities, logical-device association, mirrored
  native value, unit, device class, enum options, state class, display precision,
  availability, and unload cleanup
- Live binary-sensor proxies with stable identities, logical-device association,
  mirrored state and device class, availability, and unload cleanup
- Live switch proxies with stable identities, logical-device association, mirrored
  state and availability, command forwarding, and unload cleanup
- Native proxy-creation form with supported-domain filtering, backing-registry
  identity capture, self-proxy rejection, and immediate runtime reload
- Native identity-preserving proxy-rename form with immediate runtime reconciliation
- Native identity-preserving proxy source-rebinding flow with platform filtering,
  registry identity capture, source validation, and immediate runtime reconciliation
- Native proxy-deletion form with persistent, entity-registry, and live-runtime
  cleanup that preserves backing entities and parent logical devices
- Config-entry setup, failure cleanup, platform forwarding, unload, stored-device
  reconciliation, and reload identity tests
- Official Home Assistant pytest harness with full persisted sensor and binary-sensor
  setup, state-update, enum-option, unavailable/missing-source, unload, reload,
  registry, identity, and listener-resumption lifecycle coverage
- Privacy-preserving config-entry diagnostics for proxy and registry health
- Reproducible Nix and Python development environment
- Ruff, strict mypy, pytest, `nixd`, `nixfmt`, and shared VS Code tasks

Deferred or not yet implemented:

- Backing-device label reconciliation (deferred)
- Full-runtime lifecycle coverage for switch proxies and management-flow scenarios
- Release packaging and marketplace distribution (deferred during dogfooding)

See the [issue tracker](https://forgejo.goldenranch.app/sarah/hass-logical_devices/issues)
for active work and dogfooding findings.

## Installation

There is no supported end-user release yet. Public release packaging and marketplace
distribution are deferred while the integration is dogfooded. HACS currently
[requires a public GitHub repository](https://www.hacs.xyz/docs/faq/other_git_providers/),
so supporting it would also require an explicit decision to maintain a GitHub mirror
of this canonical Forgejo repository.

For development testing, clone the repository and link or copy
`custom_components/logical_devices` into the Home Assistant configuration directory:

```text
<home-assistant-config>/custom_components/logical_devices
```

Restart Home Assistant after initially installing the custom integration, then add
**Logical Devices** from **Settings → Devices & services → Add integration**.

The current integration supports logical-device and proxy CRUD through its Configure
dialog and exposes live sensor, binary-sensor, and switch proxies. Backing-device
labeling and supported release packaging remain deferred.

## Development

### Requirements

- Nix with flakes enabled
- direnv is optional but recommended
- Git

Python is supplied by the flake. A global Python installation is not required.

The current development target is Home Assistant 2026.11.2 on Python 3.14.

### Set Up the Environment

Clone the canonical repository:

```bash
git clone https://forgejo.goldenranch.app/sarah/hass-logical_devices.git
cd hass-logical_devices
```

Enter the development shell and create the locked Python environment:

```bash
nix develop path:.
uv sync
```

With direnv installed, approve the committed `.envrc` instead:

```bash
direnv allow
uv sync
```

### Deploy to Barbie for Dogfooding

From the repository root, synchronize the custom component to the Home Assistant
configuration on `barbie`:

```bash
nix run path:.#deploy-barbie
```

The default destination is
`barbie:/var/lib/home-assistant/custom_components/logical_devices/`. Override it if
Barbie's Home Assistant configuration moves to a different path:

```bash
LOGICAL_DEVICES_DEPLOY_TARGET='barbie:/alternate/config/custom_components/logical_devices/' \
  nix run path:.#deploy-barbie
```

The command refuses destinations outside a path ending in
`custom_components/logical_devices/`. It uses `rsync --delete-delay`, so files removed
locally are also removed from that specific remote integration directory. Preview a
deployment without changing Barbie with:

```bash
nix run path:.#deploy-barbie -- --dry-run
```

Because `/var/lib/home-assistant` is root-owned, the command runs the remote rsync
process through `sudo`; the SSH account used for `barbie` must be allowed to do so.
After deploying, reload or restart the integration in Home Assistant as appropriate.
VS Code users can run the equivalent **Deploy: Barbie** task.

### Run the Checks

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy custom_components/logical_devices tests
uv run pytest
nix flake check path:.
```

To apply formatting:

```bash
uv run ruff format .
nixfmt flake.nix
```

VS Code users can run **Project: Check**, the default build task, to execute the
non-mutating Python checks. The workspace also recommends the Python, Pylance, mypy,
Ruff, direnv, Nix IDE, and TOML extensions.

## Architecture

The backend is intentionally separated from the temporary management UI:

```mermaid
flowchart TB
    config_entry["Singleton config entry"]
    manager["LogicalDeviceManager"]
    storage["Versioned storage"]
    logical_lifecycle["Logical-device lifecycle"]
    proxy_lifecycle["Proxy-definition lifecycle"]
    platforms["Sensor, binary-sensor, and switch platforms"]
    resolver["Backing entity resolver"]
    diagnostics["Privacy-preserving config-entry diagnostics"]
    labels["Backing-device label reconciler<br/>(deferred)"]

    config_entry --> manager
    manager --> storage
    manager --> logical_lifecycle
    manager --> proxy_lifecycle
    config_entry --> platforms
    platforms --> resolver
    config_entry --> diagnostics
    config_entry -.-> labels
```

The project uses one singleton Home Assistant config entry. Logical devices and
proxies have generated UUID identities independent of their names, entity IDs, and
backing sources. Definitions are persisted in a versioned Home Assistant `Store`,
while Home Assistant's device and entity registries remain the authoritative
registries.

The initial UI uses native Home Assistant config and options flows. A dedicated panel
may be added later, after the runtime lifecycle is proven, without replacing the
backend managers.

For the complete engineering invariants and agent workflow, see
[AGENTS.md](AGENTS.md).

## Repository Layout

```mermaid
flowchart TB
    root["logical_devices/"]
    component_dir["custom_components/logical_devices/"]
    tests_dir["tests/"]
    vscode_dir[".vscode/"]
    root_files[".envrc<br/>AGENTS.md<br/>flake.nix<br/>flake.lock<br/>LICENSE<br/>pyproject.toml<br/>uv.lock"]
    component_files["__init__.py<br/>backing_entity.py<br/>binary_sensor.py<br/>brand/<br/>config_flow.py<br/>const.py<br/>diagnostics.py<br/>manager.py<br/>manifest.json<br/>models.py<br/>sensor.py<br/>strings.json<br/>switch.py<br/>translations/"]
    test_files["conftest.py<br/>test_runtime.py<br/>test_*.py"]

    root --> component_dir
    root --> tests_dir
    root --> vscode_dir
    root --> root_files
    component_dir --> component_files
    tests_dir --> test_files
```

## Contributing

Bug reports, design discussions, and focused contributions are welcome through the
[Forgejo issue tracker](https://forgejo.goldenranch.app/sarah/hass-logical_devices/issues).

Before submitting a change:

1. Preserve the central ownership model: logical devices own proxies; proxies only
   reference backing entities.
2. Keep changes incremental and independently testable.
3. Add or update tests for lifecycle behavior.
4. Keep Python fully annotated and strict-mypy clean.
5. Run the complete verification suite.
6. Update documentation and UI translations when behavior changes.

Please open an issue before making a change that introduces a new proxy platform,
changes the persistence schema, alters the singleton config-entry model, or expands
the MVP scope.

## Security and Data Handling

Logical Devices is local and self-contained. It does not require a cloud service and
is not intended to transmit Home Assistant state outside the Home Assistant instance.

Security issues should not be posted publicly until a private reporting process is
documented. For now, contact the repository owner directly through the Forgejo
instance.

## License

Logical Devices is licensed under the [Apache License 2.0](LICENSE).
