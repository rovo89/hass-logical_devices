# Logical Devices

Logical Devices is a Home Assistant custom integration for creating stable logical
devices composed of proxy entities backed by existing Home Assistant entities.

The project is under active development. The current milestone provides integration
setup, persistent logical-device and proxy definitions, native logical-device UI
management, and Home Assistant device-registry entries. Live proxy entities are not
implemented yet.

## Development

```console
nix develop path:.
uv sync
ruff format --check .
ruff check .
mypy custom_components/logical_devices tests
pytest
```
