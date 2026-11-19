"""Tests for the Logical Devices integration manifest."""

import json
from pathlib import Path


def test_integration_is_not_classified_as_a_helper() -> None:
    """Ensure proxy entities are not listed as Home Assistant helpers."""
    manifest_path = (
        Path(__file__).parents[1]
        / "custom_components"
        / "logical_devices"
        / "manifest.json"
    )

    manifest = json.loads(manifest_path.read_text())

    assert manifest["integration_type"] == "hub"
