// Automatic names for the entities of a logical device: the main entity takes
// the device name, power and energy sensors are called "Leistung" / "Energie".
// The dialogs build a plan, the panel applies it once the entities exist.
import { OTHER_CONTROL_DOMAINS, TOGGLE_DOMAINS } from "./model";

export type AutoNameKind = "main" | "power" | "energy" | "other";

export interface AutoNameEntry {
  backing_entity_id: string;
  kind: AutoNameKind;
  /** The proxy to name; without it the one backed by `backing_entity_id`. */
  proxy_id?: string;
}

export interface AutoNamePlan {
  deviceName: string;
  entities: AutoNameEntry[];
}

export interface NamingCandidate {
  entityId: string;
  domain: string;
  deviceClass?: string;
}

const sensorKind = (entity: NamingCandidate): "power" | "energy" | undefined =>
  entity.domain !== "sensor"
    ? undefined
    : entity.deviceClass === "power"
      ? "power"
      : entity.deviceClass === "energy"
        ? "energy"
        : undefined;

/**
 * Which entity becomes the main one (unless `main` is off, as when adding to an
 * existing device) and which the power / energy sensor. Everything else keeps
 * its name.
 */
export const autoNamePlan = (
  deviceName: string,
  entities: NamingCandidate[],
  { main: withMain = true }: { main?: boolean } = {},
): AutoNamePlan => {
  const main = withMain
    ? (entities.find((entity) => TOGGLE_DOMAINS.includes(entity.domain)) ??
      entities.find((entity) => OTHER_CONTROL_DOMAINS.includes(entity.domain)))
    : undefined;
  const power = entities.find((entity) => sensorKind(entity) === "power");
  const energy = entities.find((entity) => sensorKind(entity) === "energy");
  return {
    deviceName,
    entities: entities.map((entity) => ({
      backing_entity_id: entity.entityId,
      kind:
        entity === main
          ? "main"
          : entity === power
            ? "power"
            : entity === energy
              ? "energy"
              : "other",
    })),
  };
};
