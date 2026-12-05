<p align="center">
  <img src="custom_components/logical_devices/brand/icon@2x.png" width="256" alt="Logical Devices logo">
</p>

# Logical Devices

Logical Devices is a custom integration for [Home Assistant](https://www.home-assistant.io/)
that creates stable, user-defined devices composed of proxy entities backed by
existing Home Assistant entities.

- [Canonical Forgejo repository](https://forgejo.goldenranch.app/sarah/hass-logical_devices)
- [GitHub mirror for Home Assistant Marketplace](https://github.com/sdellysse/hass-logical_devices)

> [!NOTE]
> This is the rovo89 fork. On top of upstream 0.9.0 it adds disconnecting a proxy
> from its backing entity, opt-in running totals for cumulative sensor proxies, and
> a WebSocket API with an admin-only sidebar panel for managing Logical Devices
> (the Configure flow stays). Install it with Marketplace **Add from link** using
> `https://github.com/rovo89/hass-logical_devices`.

> [!WARNING]
> Logical Devices is preparing for 1.0. Version 0.9.0 is for dogfooding the ten
> supported proxy platforms and native management flows.
> See the [1.0 release checklist](#10-release-checklist).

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

For a fully synthetic entity, such as an average temperature calculated from several
sensors, create a Home Assistant helper and assign it directly to the Logical Device.

1. Create a helper that calculates the desired value from its source entities.
2. Name it `<Logical Device name> <Entity name>`. For example, name an average
   temperature helper `Upstairs Average Temperature` for the `Upstairs` Logical
   Device.
3. Open the helper entity's settings, set **Device** to the Logical Device, and save.

Use the helper entity directly in dashboards, automations, and scripts. Home
Assistant manages the helper and its device association.

## MVP Scope

The MVP provides:

- UI-based logical-device creation and deletion, with native Home Assistant device
  editing for names and areas
- UI-based logical-device detail editing for manufacturer, model, model ID, hardware
  version, software version, and serial number
- UI-based proxy creation, source rebinding, disconnecting, and deletion, with
  native Home Assistant entity editing for names
- Proxy initial names derived from the backing entity name, with a backing device
  name prefix when available. The entity registry owns proxy names.
- Radio-based initial Configure form that separates Logical Device creation from
  modification, followed by area-qualified Logical Device selection and
  device-scoped detail editing or proxy creation and modification, Proxy Entity
  selection, and modification actions
- Stable logical-device and proxy identities across restarts, renames, and rebinding
- Backing entity renames tracked through the Home Assistant entity registry when a
  registry identity is available
- Management changes applied without restarting Home Assistant. Proxy creation,
  rebinding, and deletion schedule a reload of the singleton config entry.
- Event-driven state synchronization
- Availability handling for missing and unavailable backing entities. Number
  proxies also become unavailable when the backing value is unknown, malformed,
  or non-finite.
- Automated lifecycle, registry, synchronization, and reconciliation tests

Initial proxy platforms:

- Sensor
- Binary sensor
- Number, including `set_value` delegation
- Switch, including `turn_on` and `turn_off` delegation

Platforms added after the initial MVP:

- Climate supports HVAC mode and single or ranged temperature setpoints when
  supported by the backing entity. Climate presets, fan modes, swing, and humidity
  controls are deferred.
- Select mirrors the current option and available choices and forwards selection
  changes.
- Button mirrors availability and forwards presses. Home Assistant records the
  proxy's own last-press timestamp.
- Fan mirrors on/off state, availability, and supported speed and preset controls.
  Direction and oscillation controls are deferred.
- Light mirrors on/off state, availability, brightness, and color temperature where
  supported. Other color controls, effects, and transitions are deferred.
- Cover mirrors movement state, availability, device class, and reported position.
  It forwards supported open, close, stop, and position commands. Tilt and movement
  speed controls are deferred.

The MVP does not include computed entities, expression engines, automatic device
imports, multi-source fallbacks, or a separate database.

## Current Status

Implemented:

- Custom-integration and singleton config-entry scaffolding
- Local transparent integration branding at standard and high-DPI resolutions
- Versioned Home Assistant storage models
- Stable logical-device identities, with names, areas, and descriptive metadata owned
  by Home Assistant's device registry
- Logical-device entries in Home Assistant's device registry
- Logical-device creation through Configure and deletion through Home Assistant's
  native device menu, with the device registry authoritative for names, areas, and
  descriptive metadata
- Native Logical Device detail editing for manufacturer, model, model ID, hardware
  version, software version, and serial number, with those values remaining owned by
  Home Assistant's device registry
- Stable persistent proxy identities and backing references, with names owned by Home
  Assistant's entity registry
- Manager-level proxy create, lookup, rebind, and delete operations
- Cascading proxy-definition, live-entity, entity-registry, and device-registry
  cleanup with logical-device deletion
- Registry-aware backing entity resolution, rename tracking, state subscriptions,
  rebinding, and idempotent cleanup
- Live sensor proxies with stable identities, logical-device association, mirrored
  native value, unit, device class, enum options, state class, display precision,
  availability, and unload cleanup
- Live binary-sensor proxies with stable identities, logical-device association,
  mirrored state and device class, availability, and unload cleanup
- Live number proxies with stable identities, logical-device association, mirrored
  value, range, step, mode, unit, device class, availability, command forwarding,
  and unload cleanup
- Live switch proxies with stable identities, logical-device association, mirrored
  state and availability, command forwarding, and unload cleanup
- Live climate proxies for HVAC mode, HVAC action, current temperature, and supported
  single or ranged setpoints
- Live select proxies that mirror available choices and the current option and
  forward selection changes
- Live button proxies with availability tracking and press forwarding
- Live fan proxies with availability tracking and on/off, speed, and preset controls
- Live light proxies with on/off, brightness, and color temperature controls
- Live cover proxies with movement state and supported position controls
- Native proxy-creation form with supported-domain filtering, backing-registry
  identity capture, proxy-to-proxy rejection, and a scheduled config-entry reload
- Native identity-preserving proxy source-rebinding flow limited to the same domain,
  registry identity capture, source validation, and a scheduled config-entry reload
- Native proxy disconnect action. An unbound proxy is unavailable, keeps its
  identity and history, and connects again through the rebinding flow
- Opt-in running totals for cumulative sensor proxies, for example energy meters.
  The total counts only while a backing counter is connected, restores across
  restarts, and continues without a jump after disconnecting or rebinding to a
  counter with a different reading
- Native proxy-deletion confirmation form with persistent and entity-registry
  cleanup and a scheduled config-entry reload. The backing entity and parent
  Logical Device are preserved.
- Admin-only `logical_devices/*` WebSocket API and sidebar panel for the rovo89
  fork: create a Logical Device with its proxies in one step (connected, created
  disconnected, or with a running total), connect a Logical Device to another backing
  device with suggested entity matches, disconnect it, and delete proxies and
  Logical Devices. Batches are validated first and applied completely or not at all.
  The Configure flow applies the same backing entity rules and stays as a fallback.
  The bundled panel is a placeholder until its frontend lands.
- Radio-based initial Configure form that separates Logical Device creation from
  modification, followed by area-qualified Logical Device selection and
  device-scoped detail editing or proxy creation and modification, Proxy Entity
  selection, and modification actions
- Config-entry setup, failure cleanup, platform forwarding, unload, stored-device
  reconciliation, and reload identity tests
- Home Assistant runtime tests for persisted setup, state updates, and reloads across
  the four initial platforms, plus sensor enum options and binary-sensor and switch
  availability and listener resumption
- Home Assistant runtime tests for climate command forwarding, temperature conversion,
  and rebind, for select choice updates, command forwarding, and rebind, and for
  button press forwarding across backing entity rename and rebind, and for fan and
  light command forwarding and capability changes on rebind
- Home Assistant runtime tests for cover movement, position forwarding, and
  capability changes on rebind
- End-to-end Home Assistant runtime test that uses Configure to create a Logical
  Device and sensor Proxy Entity, then rebind and delete the proxy while preserving
  both backing entities
- Config-entry diagnostics with platform counts, registry health, and backing
  state presence and availability flags. Identifiers are aliased, and backing
  state values are omitted. These flags describe the backing state, so a Number
  Proxy Entity can be unavailable even when its backing state is present and
  marked available.
- Reproducible Nix and Python development environment
- Ruff, strict mypy, pytest, `nixd`, `nixfmt`, and shared VS Code tasks

See the [issue tracker](https://forgejo.goldenranch.app/sarah/hass-logical_devices/issues)
for active work and dogfooding findings.

## Installation

### Home Assistant Marketplace

Use Home Assistant 2026.12.0 or later. Until the Marketplace catalog lists
Logical Devices, add the GitHub mirror as a custom repository. The Marketplace
installs the latest published release, or the mirror's default branch if there
are no releases yet.

1. Open **Settings → Marketplace** and select **Add from link**.
2. Connect your GitHub account if prompted.
3. Enter `https://github.com/sdellysse/hass-logical_devices` and select **Add**.
   If asked for the repository type, select **Integration**.
4. Open **Logical Devices** in the Marketplace and select **Install**. Restart
   Home Assistant if prompted.
5. Complete the integration setup when it opens, or go to
   **Settings → Devices & services → Add integration** and select **Logical Devices**.

[Home Assistant Marketplace documentation](https://www.home-assistant.io/integrations/marketplace/#adding-a-custom-repository)

### Manual installation for development

For development testing, clone the repository and link or copy
`custom_components/logical_devices` into the Home Assistant configuration directory:

```text
<home-assistant-config>/custom_components/logical_devices
```

Restart Home Assistant after initially installing the custom integration, then add
**Logical Devices** from **Settings → Devices & services → Add integration**.

### Configuration

The Configure dialog creates Logical Devices and manages device details, proxy
creation, source rebinding, and proxy deletion for a selected Logical Device. Device
details include manufacturer, model, model ID, hardware version, software version,
and serial number. Use native Home Assistant device settings to edit names and areas
or delete a Logical Device, and native entity settings to rename Proxy Entities. The
integration exposes live sensor, binary-sensor, number, switch, climate, select,
button, fan, light, and cover proxies. New Logical Devices start with the name
**Logical Device** and no area. When creating or rebinding a Proxy Entity, the
backing entity must have a registry entry or a current state. Rebinding keeps the
proxy in the same domain. **Disconnect backing entity** leaves a proxy unbound and
unavailable without deleting it; **Connect backing entity** binds it again.
Selecting **Keep a running total** when creating a sensor proxy for a cumulative
sensor (state class total or total increasing) makes the proxy add up what its
backing counter counts while connected, instead of mirroring the counter.

## Development

### Requirements

- Nix with flakes enabled on x86_64 Linux or AArch64 Linux
- direnv is optional but recommended
- Git

Python is supplied by the flake. A global Python installation is not required.

The current development target is Home Assistant 2026.12.0 on Python 3.14.2 or later
within the Python 3.14 series.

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

The explicit `path:.` commands include untracked files in the flake source.
The direnv configuration uses Git-based flake resolution and can omit those files.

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
Restart Home Assistant after deploying Python code changes so it imports the new code.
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
non-mutating Python checks. The flake check runs Ruff formatting and lint checks.
The workspace also recommends the Python, Pylance, mypy,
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
    platforms["Proxy entity platforms"]
    resolver["Backing entity resolver"]
    diagnostics["Privacy-preserving config-entry diagnostics"]

    config_entry --> manager
    manager --> storage
    manager --> logical_lifecycle
    manager --> proxy_lifecycle
    config_entry --> platforms
    platforms --> resolver
    config_entry --> diagnostics
```

The project uses one singleton Home Assistant config entry. Logical devices and
proxies have generated UUID identities independent of their names, entity IDs, and
backing sources. The versioned Home Assistant `Store` persists logical-device
identities and proxy backing relationships, while Home Assistant's device and entity
registries remain authoritative for names, areas, and other native metadata.

The initial UI uses native Home Assistant config and options flows. The rovo89 fork
adds an admin-only sidebar panel that talks to the managers through an admin-only
WebSocket API, without replacing the options flow. Both apply the same backing
entity rules.

For the complete engineering invariants and agent workflow, see
[AGENTS.md](AGENTS.md).

## 1.0 release checklist

- [ ] **Publish 0.9.0 from a Forgejo tag.** Get passing HACS and hassfest runs on
  the GitHub mirror, verify the draft ZIP and release notes, and publish the
  release using the workflow below.
- [ ] **Verify installation on Home Assistant 2026.12.0.** Install 0.9.0 from the
  Marketplace on a clean instance, add the integration through the UI, and
  verify that the manual ZIP installs the same integration.
- [ ] **Dogfood the supported scope on Barbie.** Exercise all ten proxy platforms,
  including delegated controls where applicable. Check creation, rename, rebind,
  deletion, restart, and recovery when a backing entity disappears and returns.
  Confirm proxy identities survive rename and rebind and deletion leaves backing
  entities and devices intact.
- [ ] **Close release-blocking findings.** Track findings in Forgejo and add
  regression tests for fixes. Treat broken installation, data loss, proxy ID
  changes, backing resource changes, and failures in documented behavior as
  blockers. Keep new platforms and the dedicated management panel outside this
  milestone.
- [ ] **Verify the upgrade and publish 1.0.0.** Run the full development checks
  and mirror validation. Upgrade a populated 0.9.x installation to the intended
  1.0.0 build and verify that Logical Devices, Proxy Entities, backing bindings,
  and existing automation references survive a restart. Publish the tagged
  release with upgrade notes and verify that the Marketplace offers it.

Submit to the Marketplace catalog once 0.9.0 is published and validation is
green. Catalog review can run alongside dogfooding. Users can install from the
custom repository while the submission is pending.

## Releases and Marketplace catalog

1. Set the integration version in
   [manifest.json](custom_components/logical_devices/manifest.json), run the
   development checks, and land the release commit on Forgejo. Confirm that
   GitHub has synced the commit and that **Marketplace validation** passes.
2. Tag that commit on Forgejo as `vX.Y.Z` using the manifest version. Confirm the
   tag exists on the GitHub mirror. If the mirror does not sync tags, push the
   same tag to GitHub.
3. On the GitHub mirror, open **Actions → Release Logical Devices → Run workflow**,
   select the release tag or a branch pointing to the tagged commit under
   **Use workflow from**, and enter the release tag in the **tag** field. The
   workflow runs HACS and hassfest, then creates a draft
   GitHub release with `logical_devices.zip`. The ZIP contains the installable
   `custom_components/logical_devices` tree for manual installs. Marketplace
   installs use the tagged source.
4. Review the generated release notes and ZIP in the draft, then publish the
   release.

For the first catalog submission, confirm the GitHub mirror is public and
unarchived, set a description and topics such as `home-assistant` and `hacs`, and
enable GitHub Issues. The integration's issue tracker remains on Forgejo.

After publishing, use the repository owner's personal GitHub account to fork
`hacs/default` and add `sdellysse/hass-logical_devices` in alphabetical order to
the `integration` file. Open a pull request against `master`, allow maintainer edits,
and complete the upstream checklist with links to the published release and
passing HACS and hassfest runs. Follow the
[Home Assistant catalog submission guide](https://contributors.home-assistant.io/marketplace/guides/catalog/).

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

## AI Disclaimer

Most of the code in this repository was written by ChatGPT Codex and Claude.
A senior software engineer with more than 15 years of professional experience
oversaw development.
