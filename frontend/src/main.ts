// Entry point of the Logical Devices admin panel. The integration registers
// the built bundle as a panel_custom module; Home Assistant creates the
// `logical-devices-panel` element and passes hass, narrow, route and panel.
import { LogicalDevicesPanel } from "./panel";

// Home Assistant re-imports the module when its URL changes (new cache-buster
// after a config-entry reload); a second define would throw.
if (!customElements.get("logical-devices-panel")) {
  customElements.define("logical-devices-panel", LogicalDevicesPanel);
}
