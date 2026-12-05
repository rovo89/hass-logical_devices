"""Tests for the Logical Devices integration manifest."""

import json
import struct
from pathlib import Path

INTEGRATION_PATH = Path(__file__).parents[1] / "custom_components" / "logical_devices"
PNG_BIT_DEPTH = 8


def test_integration_is_not_classified_as_a_helper() -> None:
    """Ensure proxy entities are not listed as Home Assistant helpers."""
    manifest_path = INTEGRATION_PATH / "manifest.json"

    manifest = json.loads(manifest_path.read_text())

    assert manifest["integration_type"] == "hub"


def test_manifest_declares_the_integrations_used_by_the_admin_panel() -> None:
    """The panel, its static files, and its commands need these integrations."""
    manifest = json.loads((INTEGRATION_PATH / "manifest.json").read_text())

    assert set(manifest["dependencies"]) == {
        "frontend",
        "http",
        "panel_custom",
        "websocket_api",
    }


def test_brand_icons_have_required_dimensions_and_transparency() -> None:
    """Brand icons use Home Assistant's required square transparent PNG format."""
    expected_sizes = {
        "icon.png": 256,
        "icon@2x.png": 512,
    }

    for filename, expected_size in expected_sizes.items():
        data = (INTEGRATION_PATH / "brand" / filename).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
        assert (width, height) == (expected_size, expected_size)
        assert bit_depth == PNG_BIT_DEPTH
        assert color_type in {4, 6}
