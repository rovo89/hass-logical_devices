// Placeholder admin panel: shows how many logical devices exist.
// The bundle built from the frontend project replaces this file.
class LogicalDevicesPanel extends HTMLElement {
  set hass(hass) {
    const first = this._hass === undefined;
    this._hass = hass;
    if (first) this._load();
  }

  async _load() {
    this._render("Loading ...");
    try {
      const { logical_devices: devices } = await this._hass.callWS({
        type: "logical_devices/list",
      });
      this._render(`${devices.length} logical device(s)`);
    } catch (error) {
      this._render(`Could not load: ${error.message ?? error.code}`);
    }
  }

  _render(text) {
    const heading = document.createElement("h1");
    heading.textContent = "Logical Devices";
    const status = document.createElement("p");
    status.textContent = text;
    this.style.cssText =
      "display: block; padding: 16px; color: var(--primary-text-color);";
    this.replaceChildren(heading, status);
  }
}

if (!customElements.get("logical-devices-panel")) {
  customElements.define("logical-devices-panel", LogicalDevicesPanel);
}
