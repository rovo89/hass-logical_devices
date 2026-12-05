// The derived view model: everything the panel shows is computed on every
// render from the `list` result plus the live `hass` registries and states.
import type { LocalizeFunc } from "./localize";
import {
  SUPPORTED_PLATFORMS,
  type DeviceRegistryEntry,
  type EntityRegistryDisplayEntry,
  type HassEntityState,
  type HomeAssistant,
  type LogicalDeviceInfo,
  type ProxyInfo,
} from "./types";

export type RoleStatus =
  | "pending"
  | "not_connected"
  | "unavailable"
  | "partial"
  | "connected";

/** Domains whose proxy is rendered as an on/off toggle. */
export const TOGGLE_DOMAINS = ["switch", "light", "fan"];
/** Further control domains, rendered as state text. */
export const OTHER_CONTROL_DOMAINS = [
  "cover",
  "climate",
  "select",
  "number",
  "button",
];

export const domainOf = (entityId: string) => entityId.split(".")[0] ?? "";

export const deviceName = (
  hass: HomeAssistant,
  deviceId: string | null | undefined,
  fallback = "",
): string => {
  if (!deviceId) {
    return fallback;
  }
  const device = hass.devices[deviceId];
  return device?.name_by_user ?? device?.name ?? fallback;
};

export const roleName = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
  localize: LocalizeFunc,
): string =>
  deviceName(hass, role.device_id, localize("device.fallback_name"));

export const roleArea = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
): string | undefined => {
  const device = role.device_id ? hass.devices[role.device_id] : undefined;
  return device?.area_id ? hass.areas[device.area_id]?.name : undefined;
};

export const boundProxies = (role: LogicalDeviceInfo) =>
  role.proxies.filter((proxy) => proxy.bound);

export const isUnavailableState = (state: HassEntityState | undefined) =>
  !state || state.state === "unavailable";

export const roleStatus = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
  pending: boolean,
): RoleStatus => {
  if (pending) {
    return "pending";
  }
  const bound = boundProxies(role);
  if (bound.length === 0) {
    return "not_connected";
  }
  // No entity yet (before the reload) or no state object yet (right after a
  // reload or a rename): Home Assistant is still catching up.
  if (bound.some((proxy) => !proxy.entity_id || !hass.states[proxy.entity_id])) {
    return "pending";
  }
  if (
    bound.some(
      (proxy) =>
        !proxy.resolved_backing_entity_id ||
        isUnavailableState(hass.states[proxy.entity_id!]),
    )
  ) {
    return "unavailable";
  }
  return bound.length < role.proxies.length ? "partial" : "connected";
};

const unique = <T>(items: (T | null | undefined)[]): T[] => [
  ...new Set(items.filter((item): item is T => item != null)),
];

/** Devices the bound proxies currently come from (usually one). */
export const sourceDeviceIds = (role: LogicalDeviceInfo): string[] =>
  unique(boundProxies(role).map((proxy) => proxy.backing_device_id));

/** The device the unbound proxies last came from, if any. */
export const lastDeviceId = (role: LogicalDeviceInfo): string | undefined =>
  unique(
    role.proxies
      .filter((proxy) => !proxy.bound)
      .map((proxy) => proxy.backing_device_id),
  )[0];

/** "Vorlage:" for a never-connected role, "Zuletzt:" otherwise. */
export const lastKind = (role: LogicalDeviceInfo): "template" | "last" =>
  role.proxies.every((proxy) => proxy.binding_generation === 0)
    ? "template"
    : "last";

export const controlProxy = (role: LogicalDeviceInfo): ProxyInfo | undefined =>
  role.proxies.find((proxy) => TOGGLE_DOMAINS.includes(proxy.platform)) ??
  role.proxies.find((proxy) => OTHER_CONTROL_DOMAINS.includes(proxy.platform));

export const isToggleProxy = (proxy: ProxyInfo | undefined) =>
  !!proxy && TOGGLE_DOMAINS.includes(proxy.platform);

const MEASUREMENT_ORDER: Record<string, number> = { power: 0, energy: 1 };

const measurementRank = (hass: HomeAssistant, proxy: ProxyInfo) => {
  const deviceClass = deviceClassOf(hass, proxy);
  return deviceClass && deviceClass in MEASUREMENT_ORDER
    ? MEASUREMENT_ORDER[deviceClass]!
    : 2;
};

/** The device class of a proxy: its own state, else its backing entity's. */
export const deviceClassOf = (
  hass: HomeAssistant,
  proxy: ProxyInfo,
): string | undefined => {
  const own = proxy.entity_id
    ? hass.states[proxy.entity_id]?.attributes.device_class
    : undefined;
  if (own) {
    return own;
  }
  const backingId = proxy.resolved_backing_entity_id ?? proxy.backing_entity_id;
  return hass.states[backingId]?.attributes.device_class;
};

/** Sensor proxies, power first, energy second, then the rest. */
export const measurementProxies = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
): ProxyInfo[] =>
  role.proxies
    .filter((proxy) => proxy.platform === "sensor")
    .map((proxy, index) => ({ proxy, index }))
    .sort(
      (a, b) =>
        measurementRank(hass, a.proxy) - measurementRank(hass, b.proxy) ||
        a.index - b.index,
    )
    .map((item) => item.proxy);

/** Proxies in display order: control first, then sensors, then the rest. */
export const orderedProxies = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
): ProxyInfo[] => {
  const control = role.proxies.filter(
    (proxy) =>
      TOGGLE_DOMAINS.includes(proxy.platform) ||
      OTHER_CONTROL_DOMAINS.includes(proxy.platform),
  );
  const sensors = measurementProxies(hass, role);
  const rest = role.proxies.filter(
    (proxy) => !control.includes(proxy) && !sensors.includes(proxy),
  );
  return [...control, ...sensors, ...rest];
};

/** Formatted state, or "—" when unknown, unavailable or missing. */
export const formatValue = (
  hass: HomeAssistant,
  entityId: string | null,
  localize: LocalizeFunc,
): string => {
  const state = entityId ? hass.states[entityId] : undefined;
  if (!state || state.state === "unavailable" || state.state === "unknown") {
    return localize("value.unknown");
  }
  return hass.formatEntityState(state);
};

export const stateOf = (
  hass: HomeAssistant,
  entityId: string | null | undefined,
): HassEntityState | undefined =>
  entityId ? hass.states[entityId] : undefined;

/** A device counts as online while any of its entities has a state. */
export const deviceOnline = (hass: HomeAssistant, deviceId: string): boolean =>
  Object.values(hass.entities).some(
    (entry) =>
      entry.device_id === deviceId &&
      hass.states[entry.entity_id] !== undefined &&
      hass.states[entry.entity_id]!.state !== "unavailable",
  );

export const isOwnDevice = (
  device: DeviceRegistryEntry | undefined,
  entryId: string | undefined,
) => !!device && !!entryId && device.config_entries.includes(entryId);

/**
 * All devices that serve or served as a source, plus devices of the same type
 * (manufacturer + model), without the logical devices themselves.
 */
export const sourceDevices = (
  hass: HomeAssistant,
  roles: LogicalDeviceInfo[],
  entryId: string | undefined,
): DeviceRegistryEntry[] => {
  const used = unique(
    roles.flatMap((role) => role.proxies.map((p) => p.backing_device_id)),
  )
    .map((id) => hass.devices[id])
    .filter((device): device is DeviceRegistryEntry => device !== undefined);
  const types = new Set(
    used.map((device) => `${device.manufacturer}\u0000${device.model}`),
  );
  const result = new Map<string, DeviceRegistryEntry>();
  for (const device of used) {
    result.set(device.id, device);
  }
  for (const device of Object.values(hass.devices)) {
    if (
      !result.has(device.id) &&
      !isOwnDevice(device, entryId) &&
      device.manufacturer &&
      device.model &&
      types.has(`${device.manufacturer}\u0000${device.model}`)
    ) {
      result.set(device.id, device);
    }
  }
  return [...result.values()]
    .filter((device) => !isOwnDevice(device, entryId))
    .sort((a, b) => compareNames(displayDeviceName(a), displayDeviceName(b)));
};

export const displayDeviceName = (device: DeviceRegistryEntry) =>
  device.name_by_user ?? device.name ?? "";

export const compareNames = (a: string, b: string) =>
  a.localeCompare(b, undefined, { sensitivity: "base", numeric: true });

/** Devices of the same manufacturer and model, i.e. interchangeable plugs. */
export const sameTypeDevices = (
  hass: HomeAssistant,
  deviceId: string | undefined,
  entryId: string | undefined,
): DeviceRegistryEntry[] => {
  const reference = deviceId ? hass.devices[deviceId] : undefined;
  if (!reference?.manufacturer || !reference.model) {
    return [];
  }
  return Object.values(hass.devices)
    .filter(
      (device) =>
        device.id !== reference.id &&
        device.manufacturer === reference.manufacturer &&
        device.model === reference.model &&
        !isOwnDevice(device, entryId),
    )
    .sort((a, b) => compareNames(displayDeviceName(a), displayDeviceName(b)));
};

/** Roles currently bound to a device. */
export const rolesUsingDevice = (
  roles: LogicalDeviceInfo[],
  deviceId: string,
): LogicalDeviceInfo[] =>
  roles.filter((role) => sourceDeviceIds(role).includes(deviceId));

/**
 * Disconnected roles that were connected to the device before. A role that
 * has the device only as its template ("Vorlage") never used it.
 */
export const rolesLastUsingDevice = (
  roles: LogicalDeviceInfo[],
  deviceId: string,
): LogicalDeviceInfo[] =>
  roles.filter(
    (role) =>
      boundProxies(role).length === 0 &&
      lastKind(role) === "last" &&
      lastDeviceId(role) === deviceId,
  );

/**
 * An entity's name without its device name prefix, as Home Assistant's device
 * page shows it. `main` marks an entity whose name is just the device name
 * (nothing left after stripping the prefix); `name` is then the full friendly
 * name.
 */
const resolveShortName = (
  hass: HomeAssistant,
  entityId: string,
  deviceId?: string | null,
): { name: string; main: boolean } => {
  const entry = hass.entities[entityId];
  if (entry?.name) {
    return { name: entry.name, main: false };
  }
  const friendly =
    hass.states[entityId]?.attributes.friendly_name ?? humanize(entityId);
  const name = deviceName(hass, deviceId ?? entry?.device_id);
  if (name && friendly.toLowerCase().startsWith(name.toLowerCase())) {
    const stripped = friendly.slice(name.length).replace(/^[\s:·-]+/, "");
    return stripped
      ? { name: stripped, main: false }
      : { name: friendly, main: true };
  }
  return { name: friendly, main: false };
};

/**
 * The entity's name without its device name prefix. Falls back to the full
 * friendly name (the main entity of a device is usually named after the
 * device).
 */
export const entityShortName = (
  hass: HomeAssistant,
  entityId: string,
  deviceId?: string | null,
): string => resolveShortName(hass, entityId, deviceId).name;

/**
 * The localized name of an entity domain ("Schalter"). Home Assistant loads the
 * "title" translations lazily, so the entity component's name, which is always
 * loaded, comes second; the capitalized domain is the last resort.
 */
export const domainTitle = (hass: HomeAssistant, domain: string): string =>
  hass.localize(`component.${domain}.title`) ||
  hass.localize(`component.${domain}.entity_component._.name`) ||
  domain.charAt(0).toUpperCase() + domain.slice(1);

/**
 * The name of a source entity next to its device name ("Fake Plug 01 · …"):
 * the short name, or the domain's name for the device's main entity, which
 * would only repeat the device name.
 */
export const sourceEntityName = (
  hass: HomeAssistant,
  entityId: string,
  deviceId?: string | null,
): string => {
  const { name, main } = resolveShortName(hass, entityId, deviceId);
  return main ? domainTitle(hass, domainOf(entityId)) : name;
};

/** The entity a proxy reads from (the current one, else the last) with its device's and its own name. */
export const proxySource = (hass: HomeAssistant, proxy: ProxyInfo) => {
  const entityId = proxy.resolved_backing_entity_id ?? proxy.backing_entity_id;
  return {
    entityId,
    device: deviceName(hass, proxy.backing_device_id, ""),
    entity: sourceEntityName(hass, entityId, proxy.backing_device_id),
  };
};

export const humanize = (entityId: string) =>
  (entityId.split(".")[1] ?? entityId)
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");

export const isCumulative = (state: HassEntityState | undefined) =>
  state?.attributes.state_class === "total" ||
  state?.attributes.state_class === "total_increasing";

/** Sensors that count up: the only valid sources of a running total. */
export const cumulativeSensorIds = (hass: HomeAssistant): string[] =>
  Object.values(hass.states)
    .filter(
      (state) => domainOf(state.entity_id) === "sensor" && isCumulative(state),
    )
    .map((state) => state.entity_id);

/** Entity IDs of all logical-device proxies, which cannot serve as a source. */
export const proxyEntityIds = (
  hass: HomeAssistant,
  roles: LogicalDeviceInfo[],
): string[] =>
  unique([
    ...roles.flatMap((role) => role.proxies.map((proxy) => proxy.entity_id)),
    ...Object.values(hass.entities)
      .filter((entry) => entry.platform === "logical_devices")
      .map((entry) => entry.entity_id),
  ]);

export const isSupportedDomain = (entityId: string) =>
  (SUPPORTED_PLATFORMS as readonly string[]).includes(domainOf(entityId));

export interface TemplateEntity {
  entry: EntityRegistryDisplayEntry;
  state: HassEntityState | undefined;
  name: string;
  domain: string;
  cumulative: boolean;
  diagnostic: boolean;
  preChecked: boolean;
}

/** The entities of a device that can back a proxy, for the create dialog. */
export const templateEntities = (
  hass: HomeAssistant,
  deviceId: string,
): TemplateEntity[] =>
  Object.values(hass.entities)
    .filter(
      (entry) =>
        entry.device_id === deviceId &&
        !entry.hidden &&
        isSupportedDomain(entry.entity_id) &&
        entry.platform !== "logical_devices",
    )
    .map((entry) => {
      const state = hass.states[entry.entity_id];
      const domain = domainOf(entry.entity_id);
      const diagnostic = !!entry.entity_category;
      const deviceClass = state?.attributes.device_class;
      const preChecked =
        !diagnostic &&
        ([...TOGGLE_DOMAINS, ...OTHER_CONTROL_DOMAINS].includes(domain) ||
          (domain === "sensor" &&
            (deviceClass === "power" || deviceClass === "energy")));
      return {
        entry,
        state,
        name: entityShortName(hass, entry.entity_id, deviceId),
        domain,
        cumulative: isCumulative(state),
        diagnostic,
        preChecked,
      };
    })
    .sort((a, b) => {
      const rank = (item: TemplateEntity) =>
        TOGGLE_DOMAINS.includes(item.domain)
          ? 0
          : OTHER_CONTROL_DOMAINS.includes(item.domain)
            ? 1
            : item.state?.attributes.device_class === "power"
              ? 2
              : item.state?.attributes.device_class === "energy"
                ? 3
                : 4;
      return rank(a) - rank(b) || compareNames(a.name, b.name);
    });

/**
 * Entity-ID slug the way Home Assistant builds object IDs: lower case, umlauts
 * and accents transliterated (Küche → kuche, ß → ss), everything else "_".
 */
export const slugify = (text: string): string => {
  const special: Record<string, string> = {
    ß: "ss",
    æ: "ae",
    ø: "o",
    œ: "oe",
    ð: "d",
    þ: "th",
    ł: "l",
  };
  const slug = text
    .toLowerCase()
    .replace(/[ßæøœðþł]/g, (char) => special[char] ?? char)
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return slug || "unknown";
};
