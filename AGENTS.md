# Logical Devices Agent Guide

This file contains the working rules and project context for coding agents operating
in this repository. Read it before changing code.

## Project Purpose

Logical Devices (`logical_devices`) is an Apache-2.0-licensed Home Assistant custom
integration. It creates user-defined logical devices containing proxy entities backed
by existing Home Assistant entities. Development and issue tracking use the
[canonical Forgejo repository](https://forgejo.goldenranch.app/sarah/hass-logical_devices).
The [GitHub mirror](https://github.com/sdellysse/hass-logical_devices) provides
custom-repository installation through Home Assistant Marketplace.

The central invariant is:

> Logical devices own proxy entities. Proxy entities reference backing entities.
> Backing devices are never assigned to or modified by logical devices.

End users must be able to manage the integration entirely through the Home Assistant
UI. Do not require YAML, Python, templates, or an external service.

## Required Terminology

Use these terms consistently in code, UI text, tests, and documentation:

- **Logical Device**: A user-defined Home Assistant device owned by this integration.
- **Proxy Entity**: An entity owned by this integration that mirrors and delegates to
  one backing entity.
- **Backing Entity**: An existing Home Assistant entity supplying a proxy's state and
  behavior.
- **Backing Device**: The Home Assistant device associated with a backing entity, if
  any.

Never use “physical device” as a synonym for backing device. A backing device may be
physical, software-defined, or virtual.

## Non-Negotiable Domain Rules

1. A logical device contains only proxy entities, never backing devices.
2. Each proxy belongs to exactly one logical device.
3. Each proxy references at most one backing entity in the MVP. A disconnected
   (unbound) proxy keeps its last reference only for its initial name; it neither
   resolves nor subscribes to it.
4. A logical device may contain proxies sourced from multiple backing devices.
5. Entities from one backing device may feed multiple logical devices.
6. Multiple proxies may reference the same backing entity.
7. Never move, import, reassign, rename, disable, or delete backing entities or
   backing devices.
8. Backing entities without a device association must work.
9. Proxy-to-proxy mappings are rejected in the MVP. Do not add graph or cycle support
   until this decision is explicitly revisited.
10. Deleting a logical device deletes its proxies and integration-owned registry
    records, listeners, and configuration, but never its backing resources.

## Identity and Persistence

- The integration uses one singleton config entry to manage all logical devices.
- Persist definitions in a versioned Home Assistant `Store`; do not introduce a
  separate database.
- Logical-device and proxy identities are generated UUIDs.
- Persist logical-device identity only; Home Assistant's device registry is
  authoritative for logical-device names, areas, and descriptive metadata.
- Home Assistant's entity registry is authoritative for proxy names. Do not persist
  proxy display names in integration storage.
- A proxy's initial native name uses the backing entity's registry name, then its
  friendly state name or a humanized entity ID as fallbacks. Prefix the backing
  device name when the device has one.
- A proxy unique ID must not depend on its name, entity ID, backing entity, backing
  device, or logical-device display name.
- Renaming or moving a logical device must preserve proxy identities.
- Rebinding a proxy must preserve its unique ID and entity-registry identity.
- Store the backing entity-registry entry ID when available, plus the entity ID
  recorded at creation or rebinding. Resolve ordinary renames through the registry
  at runtime. Use an entity-ID-only binding for entities without registry entries.
  If a stored registry identity no longer resolves, the proxy becomes unavailable
  until that identity resolves again or the user rebinds the proxy.
- Persisted data is parsed at the storage boundary into typed immutable models.
  Reject malformed or inconsistent stored data explicitly.
- Removing a proxy permanently removes its entity-registry entry. Re-adding the same
  source creates a new proxy identity.
- Every connect, rebind, or disconnect increases the proxy's persisted
  `binding_generation`. Definitions stored without it start at generation 0.

## MVP Scope

Initial proxy platforms:

- `sensor`
- `binary_sensor`
- `number`
- `switch`

Platforms added after the initial MVP are `climate`, `select`, `button`, `fan`,
`light`, and `cover`. Keep shared management and source-resolution logic
platform-independent.

Out of scope for the MVP:

- Computed or multi-source entities, apart from the opt-in running total of one
  cumulative backing sensor
- Expression engines
- Automatic backing-device imports
- Moving backing entities between devices
- Modifying original integrations
- Multi-source fallback behavior
- Supporting every Home Assistant platform
- A custom database or external controller

## Proxy Behavior

- Use event-driven state tracking rather than polling.
- A proxy is unavailable when it is disconnected or when its backing entity is
  unavailable or missing. Never present a stale measurement as valid.
- Sensors mirror native value, native unit, device class, enum options, state class,
  effective display precision, availability, and only attributes appropriate for a
  sensor.
- A sensor proxy created with *Keep a running total* (`running_total`) does not
  mirror its cumulative backing counter. It publishes state class `total` with its
  own `last_reset` (the start of the total), counts only the counter's growth while
  bound (`carry + reading - baseline`), and starts a new segment at the first
  reading of each binding generation, so disconnecting or rebinding never makes it
  jump. Backing resets count from zero as in Home Assistant statistics: a changed
  `last_reset`, or a `total_increasing` drop below 90 percent of the last reading.
  Compatible units are converted into the unit fixed at creation. The running total
  restores its state before it subscribes to the backing entity. Creating or
  rebinding one requires a cumulative sensor with a convertible unit.
- Binary sensors mirror binary state, device class, and availability.
- Numbers mirror native value, minimum, maximum, step, mode, native unit, device
  class, and availability, and delegate `set_value` to the backing number.
  An unknown, malformed, or non-finite backing value also makes the proxy
  unavailable.
- Switches mirror on/off state and delegate `turn_on` and `turn_off` to the backing
  switch.
- Climate proxies mirror HVAC mode, action, current temperature, and supported
  setpoints, and forward HVAC mode and setpoint changes.
  Climate preset, fan mode, swing, and humidity controls are deferred.
- Select proxies mirror the current option, available choices, and availability, and
  delegate `select_option` to the backing entity.
- Button proxies mirror availability and delegate `press` to the backing entity.
  Home Assistant manages the proxy's own last-press timestamp.
- Fan proxies mirror on/off state, availability, and supported speed and preset
  controls. They forward on/off, percentage, and preset commands. Direction and
  oscillation controls are deferred.
- Light proxies mirror availability, on/off state, and supported brightness and
  color temperature controls. Other color controls, effects, and transitions are deferred.
- Cover proxies mirror movement state, availability, device class, and reported
  position. They forward supported open, close, stop, and position commands.
  Tilt and movement speed controls are deferred.
- Do not blindly copy backing entity attributes.
- Subscribe and unsubscribe through one idempotent lifecycle path used by removal,
  rebinding, config-entry unload, and logical-device deletion.
- The Configure rebind flow persists the new backing reference and schedules a
  reload of the singleton config entry. Unload removes old subscriptions and setup
  subscribes to the new backing entity and refreshes its state and capabilities
  while preserving proxy identity.
- The Configure disconnect action marks the proxy unbound and schedules the same
  reload. For an unbound proxy, the rebind flow acts as "Connect backing entity".
- Listen for entity-registry updates so ordinary backing entity renames continue to
  resolve through registry identity.

## UI Direction

- Use native Home Assistant config and options flows for the MVP.
- Use native selectors. Configure uses an entity selector for backing entities and
  shows area names in the Logical Device dropdown when available. Use Home
  Assistant's native device settings to change a Logical Device's area.
- Decision for the rovo89 fork: it adds an admin-only sidebar panel
  (`/logical-devices`) at the owner's request, for the day-to-day management of
  Logical Devices, Proxy Entities, and their bindings, for example moving a role
  between smart plugs each season. The upstream project keeps the dedicated panel
  deferred. The Configure options flow stays as the fallback; do not remove it.
- The panel talks to the backend only through the `logical_devices/*` WebSocket
  commands, which are admin-only. Names, areas, states, and icons come from Home
  Assistant itself: the panel renames and moves Logical Devices and edits Proxy
  Entities through Home Assistant's own registry commands.
- Keep managers independent of the UI. The options flow and the WebSocket API both
  call the same manager operations and the same backing entity rules in
  `backing_validation.py`; never copy those rules into a UI layer.
- Batch operations (a Logical Device with its Proxy Entities, several bindings at
  once) validate everything first, save once, and either apply completely or not at
  all. Every save notifies WebSocket subscribers, and so does every finished reload
  of the config entry that follows a change.
- The panel stays registered across a reload of the config entry. Home Assistant's
  frontend leaves a panel that disappears, so removal waits until the entry stays
  unloaded.
- Keep Logical Device names, areas, and descriptive metadata in Home Assistant's
  device registry. The Configure flow may edit manufacturer, model, model ID,
  hardware version, software version, and serial number.
- Logical-device and proxy deletion must require explicit confirmation.
- UI copy may show backing device information for identification, but must never imply
  that the backing device is assigned to a logical device.

## Current Repository State

Implemented:

- Loadable custom-integration scaffold and singleton config flow
- Local transparent integration branding at standard and high-DPI resolutions
- Versioned storage models
- Persistent logical-device identities; names, areas, and descriptive metadata remain
  registry-owned
- Home Assistant device-registry creation, lookup, and removal
- Logical-device creation through Configure and deletion through Home Assistant's
  native device menu, with the device registry authoritative for names, areas, and
  descriptive metadata
- Native Logical Device detail editing for manufacturer, model, model ID, hardware
  version, software version, and serial number, with those values remaining
  device-registry-owned
- Persistent proxy identities and backing references; names remain registry-owned
- Manager-level proxy create, lookup, rebind, and delete operations
- Cascading proxy-definition, live-entity, entity-registry, and device-registry
  cleanup when a logical device is deleted
- Registry-aware backing entity resolution, rename tracking, state subscriptions,
  rebinding, and idempotent cleanup
- Config-entry forwarding and unloading for all ten supported proxy platforms
- Live sensor proxies with stable identity, logical-device association, state and
  unit, device-class, enum-option, state-class, and display-precision mirroring,
  availability, and subscription cleanup
- Live binary-sensor proxies with stable identity, logical-device association, state
  and device-class mirroring, availability, and subscription cleanup
- Live number proxies with stable identity, logical-device association, value, range,
  step, mode, unit, and device-class mirroring, availability, registry-aware command
  forwarding, and cleanup
- Live switch proxies with stable identity, logical-device association, state and
  availability mirroring, registry-aware command forwarding, and cleanup
- Live climate proxies with HVAC mode, action, temperature and setpoint mirroring,
  registry-aware mode and setpoint forwarding
- Live select proxies with current-option and available-choice mirroring and
  registry-aware selection forwarding
- Live button proxies with availability tracking and registry-aware press forwarding
- Live fan proxies with on/off, speed, and preset mirroring and command forwarding
- Live light proxies with on/off, brightness, and color temperature controls
- Live cover proxies with movement state and supported position controls
- Native proxy-creation options flow with supported-domain filtering, registry
  identity capture, proxy-to-proxy rejection, and a scheduled config-entry reload.
  The backing entity must have a registry entry or a current state.
- Native identity-preserving proxy source-rebinding flow with the same source
  validation, a same-domain requirement, and a scheduled config-entry reload
- Native identity-preserving proxy disconnect action; unbound proxies are
  unavailable, keep their registry identity, and connect again through the
  rebind flow
- Opt-in running-total sensor proxies for cumulative backing counters, with
  generation-based segments, Home Assistant-compatible reset handling, unit
  conversion, restore before subscription, Configure validation, and diagnostics
  for running totals sharing one backing counter
- Native proxy-deletion options flow with persistent, entity-registry, and runtime
  cleanup that preserves backing entities and parent logical devices
- Shared backing entity rules (`backing_validation.py`) that the options flow and the
  WebSocket API both apply: supported domain, existing entity, no proxy-to-proxy
  mapping, same platform on rebinding, and the running-total checks
- Batch manager operations: create a Logical Device with its Proxy Entities, create
  several proxies, create proxies unbound, and apply several bindings at once. Each
  validates everything first, saves once, and is atomic. Every save is announced
  through the dispatcher.
- Admin-only `logical_devices/*` WebSocket API (`websocket_api.py`) for listing,
  creating, binding, unbinding, and deleting Logical Devices and Proxy Entities, with
  a bind preview that suggests matching entities of another backing device and a
  subscription that reports every change and every finished reload
- Admin-only sidebar panel `logical-devices`, registered with the config entry and
  kept across reloads, with its static files below `/logical_devices/frontend`. The
  bundled frontend is a placeholder until the panel's frontend replaces it.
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
- End-to-end Home Assistant runtime coverage for one sensor scenario through
  Configure. The test creates a Logical Device and Proxy Entity, rebinds the proxy,
  and confirms its deletion.
- Config-entry diagnostics with aliased identifiers, platform counts, and
  registry and backing-state health flags. Backing availability in diagnostics
  describes only the backing state, independently of proxy value validation.
- Python 3.14 Nix development shell and locked Python dependencies
- Ruff, strict mypy, pytest, VS Code tasks, `nixd`, and `nixfmt`
- GitHub mirror and root `hacs.json` for Marketplace custom-repository installation
- GitHub workflows for HACS and hassfest validation and draft release packaging

Marketplace catalog submission requires a published GitHub release and passing
validation runs. Follow the release and catalog instructions in [README.md](README.md#releases-and-marketplace-catalog).

Version 0.9.0 is the dogfooding milestone for 1.0. Follow the
[1.0 release checklist](README.md#10-release-checklist) and prioritize concrete
findings from Barbie as small regression-tested commits.

## Repository Layout

```text
custom_components/logical_devices/
  __init__.py       Config-entry setup and unload
  backing_entity.py Registry-aware backing resolution and event subscriptions
  backing_validation.py Backing entity rules shared by the flow and the WebSocket API
  bind_preview.py   Entity suggestions when a Logical Device moves to a backing device
  binary_sensor.py  Live binary-sensor proxy platform
  button.py         Live button proxy platform and press forwarding
  climate.py        Live climate proxy platform and command forwarding
  cover.py          Live cover proxy platform and command forwarding
  brand/            Local Home Assistant integration icons
  config_flow.py    Initial setup and temporary native management UI
  const.py          Integration constants
  diagnostics.py    Redacted config-entry structural diagnostics
  fan.py            Live fan proxy platform and command forwarding
  frontend/         Static files of the admin panel (committed bundle)
  light.py          Live light proxy platform and command forwarding
  manager.py        Logical-device, device-metadata, and proxy-definition lifecycle
  models.py         Strict persistent models and validation
  number.py         Live number proxy platform and command forwarding
  panel.py          Admin sidebar panel and static path registration
  proxy_name.py     Home Assistant-native initial proxy naming
  select.py         Live select proxy platform and command forwarding
  running_total.py  Running-total accounting for cumulative sensor proxies
  sensor.py         Live sensor proxy platform and running-total sensor proxies
  switch.py         Live switch proxy platform and command forwarding
  websocket_api.py  Admin-only logical_devices/* commands for the panel
  manifest.json     Home Assistant integration manifest
  strings.json      Source UI strings
  translations/     Localized UI strings
tests/
  conftest.py        Official Home Assistant pytest harness configuration
  test_runtime.py    Home Assistant runtime tests for the four initial platforms
  plugs.py           Tasmota-like smart plugs as backing devices for tests
  test_backing_validation.py  Backing entity rules shared by flow and WebSocket API
  test_bind_preview.py        Entity suggestions for moving to a backing device
  test_button.py     Runtime button press, rename, and rebind tests
  test_climate.py    Runtime climate command, conversion, and rebind tests
  test_cover.py      Runtime cover command and capability rebind tests
  test_fan.py        Runtime fan command and capability rebind tests
  test_light.py      Runtime light command and capability rebind tests
  test_management_flow.py  End-to-end Configure flow and live proxy lifecycle test
  test_panel.py      Panel registration, reload survival, removal, and static files
  test_running_total.py    Running-total accounting, readings, and units
  test_running_total_flow.py  End-to-end running totals across bindings and restarts
  test_select.py     Runtime select choice, command, and rebind tests
  test_websocket_api.py  Admin-only WebSocket API against a live config entry
  test_*.py          Focused unit and lifecycle tests
flake.nix            Canonical development shell and Nix checks
flake.lock           Locked Nix inputs
pyproject.toml       Python dependencies and tool configuration
uv.lock              Locked Python environment
hacs.json            Home Assistant Marketplace repository metadata
.github/workflows/   Marketplace validation and draft GitHub release packaging
.vscode/             Shared editor recommendations, settings, and tasks
LICENSE              Apache License 2.0
```

Do not treat these conceptual boundaries as a mandate for needless abstractions.
Prefer small cohesive modules, but split platform entities and backing resolution out
of `manager.py` as those features are introduced.

## Development Environment

`flake.nix` is the canonical development entry point. It defines outputs for
`x86_64-linux` and `aarch64-linux`. Do not assume a global Python.

Initial setup:

```bash
nix develop path:.
uv sync
```

Normal verification:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy custom_components/logical_devices tests
uv run pytest
nix flake check path:.
```

Use `uv run ruff format .` to format Python. Use `nixfmt flake.nix` to format the
flake. The flake check runs Ruff formatting and lint checks. The default VS Code
build task also runs strict mypy and pytest.

For dogfooding, `nix run path:.#deploy-barbie` synchronizes only
`custom_components/logical_devices/` to Barbie. The target defaults to
`barbie:/var/lib/home-assistant/custom_components/logical_devices/` and can be
overridden with `LOGICAL_DEVICES_DEPLOY_TARGET`, but must still end in the
integration-specific directory. The command uses scoped `rsync --delete-delay`; use
`-- --dry-run` when previewing changes. Restart Home Assistant after deploying
Python code changes. Barbie's configuration root is protected, so the remote rsync
process runs through `sudo`.

The project currently targets Home Assistant 2026.12.0 and Python 3.14.2 or later
within the Python 3.14 series. Before changing Home Assistant versions or using
uncertain APIs, verify them against the installed Home Assistant source and current
official developer documentation. Prefer installed source as the exact-version
authority.

## Python and Type-Checking Standards

- Fully annotate project code, including return types.
- Strict mypy must pass.
- Prefer precise types, immutable dataclasses, literals, and narrow interfaces.
- Contain `Any` at serialization and Home Assistant framework boundaries.
- Do not allow untyped dictionaries or `Any` to spread into managers or entities.
- Avoid blanket `# type: ignore`. Any necessary ignore must include an error code and
  should explain a non-obvious framework limitation.
- Do not disable strict checking for an entire module to work around one API boundary.
- Keep Ruff configuration centralized in `pyproject.toml`.
- Home Assistant 2026.11 uses `probatio.Schema` for flow schemas. Do not copy older
  examples using `voluptuous.Schema` without verifying compatibility.
- Use current Python 3.14 syntax. Do not add `from __future__ import annotations`.

## Home Assistant Engineering Standards

- Use supported public Home Assistant APIs.
- Follow Home Assistant's asynchronous execution model; never block the event loop.
- Use device and entity registries as authoritative registries, not as integration
  persistence.
- Logical devices are device-registry entries identified by `(DOMAIN, uuid)` and tied
  to the singleton config entry.
- Proxy entities must use their proxy UUID as `unique_id` and associate with their
  logical device via device identifiers.
- Runtime add/remove/rebind must work without restart.
- Cleanup must be idempotent and must not leak listeners or orphan registry entries.
- Log lifecycle failures with enough identity and source context to diagnose them,
  without logging secrets.
- Provide diagnostics where useful as the integration matures.

## Testing Expectations

- Add tests with every lifecycle feature; do not defer all testing to a quality phase.
- Cover persistence round trips and invalid stored data.
- Cover stable identity through rename, reload, restart, and source rebinding.
- Cover runtime create/remove and listener cleanup.
- Cover missing, unavailable, renamed, removed, and reappearing backing entities.
- Cover multiple proxies sharing one source and one backing device.
- Cover logical-device deletion without modifying backing resources.
- Prefer observable behavior over private implementation details.
- Run focused tests while iterating, then the complete verification suite before
  committing.
- The coverage target in `pyproject.toml` remains aspirational during dogfooding and
  is not part of the normal check command yet; do not lower it merely to make an
  incomplete test suite appear green.

## Change Discipline

- Work in small, functional, testable milestones.
- Do not implement all proxy platforms or the full UI in one change.
- Inspect the worktree before editing and preserve unrelated user changes.
- Use `apply_patch` for manual file edits.
- Keep persisted schema changes backward compatible or add an explicit storage
  migration before bumping the storage version.
- Do not change a proxy's stable identity during rename or rebind.
- Do not make destructive changes to backing resources.
- Do not add dependencies without a concrete need and an updated lock file.
- Keep `strings.json` and `translations/en.json` synchronized for UI changes.
- Update this file and the README when architecture, scope, commands, or milestone
  status materially changes.
- During dogfooding, prefer observed runtime gaps over speculative feature work.
- Do not commit unless the user asks. When asked, verify the relevant checks first and
  report the resulting commit hash.

## Decision Escalation

Proceed independently on ordinary implementation details. Stop and ask before making
a choice that would materially change any of these agreed decisions:

- Multiple config entries instead of the singleton model
- Proxy-to-proxy mappings in the MVP
- Removing the options flow, or letting the panel bypass the manager or the shared
  backing entity rules (the rovo89 fork has the owner's go for an admin panel; the
  upstream project does not)
- YAML configuration
- Multiple backing entities per proxy
- A separate database or external service
- Changing ownership or metadata of backing entities or devices
- Supporting a new platform in a way that requires rewriting shared managers

