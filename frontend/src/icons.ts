// Entity icons: Home Assistant's own ha-state-icon when defined, otherwise a
// domain/device-class default from @mdi/js.
import {
  mdiCheckboxMarkedCircleOutline,
  mdiEye,
  mdiFan,
  mdiFlash,
  mdiFormatListBulleted,
  mdiGestureTapButton,
  mdiLightbulb,
  mdiLightningBolt,
  mdiRayVertex,
  mdiThermometer,
  mdiThermostat,
  mdiToggleSwitch,
  mdiToggleSwitchOffOutline,
  mdiWaterPercent,
  mdiWindowShutter,
} from "@mdi/js";
import { html, type TemplateResult } from "lit";
import { isDefined, renderSvgIcon } from "./elements";
import { domainOf } from "./model";
import type { HassEntityState } from "./types";

const SENSOR_ICONS: Record<string, string> = {
  power: mdiFlash,
  energy: mdiLightningBolt,
  temperature: mdiThermometer,
  humidity: mdiWaterPercent,
};

const DOMAIN_ICONS: Record<string, string> = {
  switch: mdiToggleSwitch,
  light: mdiLightbulb,
  fan: mdiFan,
  cover: mdiWindowShutter,
  climate: mdiThermostat,
  select: mdiFormatListBulleted,
  number: mdiRayVertex,
  button: mdiGestureTapButton,
  binary_sensor: mdiCheckboxMarkedCircleOutline,
  sensor: mdiEye,
};

export const defaultIconPath = (
  entityId: string,
  state: HassEntityState | undefined,
): string => {
  const domain = domainOf(entityId);
  if (domain === "sensor") {
    const deviceClass = state?.attributes.device_class;
    return (deviceClass && SENSOR_ICONS[deviceClass]) || mdiEye;
  }
  if (domain === "switch" && state?.state === "off") {
    return mdiToggleSwitchOffOutline;
  }
  return DOMAIN_ICONS[domain] ?? mdiEye;
};

/**
 * The icon of an entity. With a state object HA's ha-state-icon resolves the
 * registry icon, the integration's icon translations and the state-dependent
 * defaults; without one (or without HA's element) a domain default is used.
 */
export const renderEntityIcon = (
  entityId: string,
  state: HassEntityState | undefined,
  options: { class?: string } = {},
): TemplateResult => {
  if (state && isDefined("ha-state-icon")) {
    return html`<ha-state-icon
      class=${options.class ?? ""}
      .stateObj=${state}
    ></ha-state-icon>`;
  }
  const icon = state?.attributes.icon;
  if (icon && isDefined("ha-icon")) {
    return html`<ha-icon class=${options.class ?? ""} .icon=${icon}></ha-icon>`;
  }
  return renderSvgIcon(defaultIconPath(entityId, state), {
    class: options.class,
  });
};
