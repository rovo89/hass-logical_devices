// The parts of Home Assistant's frontend objects the panel uses, and the
// backend contract of the logical_devices/* WebSocket commands (see
// custom_components/logical_devices/websocket_api.py).

export interface HassEntityState {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown> & {
    friendly_name?: string;
    icon?: string;
    device_class?: string;
    state_class?: string;
    unit_of_measurement?: string;
  };
  last_changed: string;
  last_updated: string;
}

export interface EntityRegistryDisplayEntry {
  entity_id: string;
  name?: string;
  icon?: string;
  device_id?: string;
  area_id?: string;
  labels: string[];
  hidden?: boolean;
  entity_category?: "config" | "diagnostic";
  translation_key?: string;
  platform?: string;
  display_precision?: number;
  has_entity_name?: boolean;
}

export interface DeviceRegistryEntry {
  id: string;
  config_entries: string[];
  manufacturer: string | null;
  model: string | null;
  model_id: string | null;
  name: string | null;
  name_by_user: string | null;
  area_id: string | null;
  disabled_by: string | null;
  identifiers: [string, string][];
}

export interface AreaRegistryEntry {
  area_id: string;
  name: string;
  icon?: string | null;
}

export interface HassConnection {
  subscribeMessage<T>(
    callback: (message: T) => void,
    message: Record<string, unknown>,
  ): Promise<() => Promise<void>>;
  addEventListener(event: "ready" | "disconnected", callback: () => void): void;
  removeEventListener(
    event: "ready" | "disconnected",
    callback: () => void,
  ): void;
}

export interface HomeAssistant {
  states: Record<string, HassEntityState>;
  entities: Record<string, EntityRegistryDisplayEntry>;
  devices: Record<string, DeviceRegistryEntry>;
  areas: Record<string, AreaRegistryEntry>;
  language: string;
  locale: { language: string };
  config: { language: string; version: string };
  dockedSidebar: "docked" | "always_hidden" | "auto";
  themes?: { darkMode?: boolean };
  user?: { is_admin: boolean; name: string };
  connection: HassConnection;
  localize(key: string, values?: Record<string, string | number>): string;
  callWS<T>(message: Record<string, unknown>): Promise<T>;
  callService(
    domain: string,
    service: string,
    serviceData?: Record<string, unknown>,
    target?: Record<string, unknown>,
  ): Promise<unknown>;
  formatEntityState(stateObj: HassEntityState, state?: string): string;
}

export interface Route {
  prefix: string;
  path: string;
}

export interface PanelInfo {
  url_path: string;
  title: string | null;
  config: Record<string, unknown> | null;
}

// --- Backend contract ---------------------------------------------------------

export type ProxyPlatform =
  | "binary_sensor"
  | "button"
  | "climate"
  | "cover"
  | "fan"
  | "light"
  | "number"
  | "select"
  | "sensor"
  | "switch";

export const SUPPORTED_PLATFORMS: readonly ProxyPlatform[] = [
  "binary_sensor",
  "button",
  "climate",
  "cover",
  "fan",
  "light",
  "number",
  "select",
  "sensor",
  "switch",
];

export interface ProxyInfo {
  id: string;
  platform: ProxyPlatform;
  /** The proxy's own entity ID; null until the reload after its creation. */
  entity_id: string | null;
  bound: boolean;
  binding_generation: number;
  /** Stored, i.e. last, backing entity ID. */
  backing_entity_id: string;
  backing_entity_registry_id: string | null;
  /** Current backing entity; null when unbound or unresolvable. */
  resolved_backing_entity_id: string | null;
  /** Device of the resolved backing entity, or of the last one when unbound. */
  backing_device_id: string | null;
  running_total: boolean;
  running_total_unit: string | null;
}

export interface LogicalDeviceInfo {
  id: string;
  device_id: string | null;
  proxies: ProxyInfo[];
}

export interface ListResult {
  entry_id: string;
  logical_devices: LogicalDeviceInfo[];
}

export interface ProxySpec {
  backing_entity_id: string;
  running_total?: boolean;
  bound?: boolean;
}

export interface CreateResult {
  logical_device_id: string;
  device_id: string | null;
}

export interface BindPreviewRow {
  proxy_id: string;
  candidates: string[];
  suggested: string | null;
}

export interface BindPreviewResult {
  mapping: BindPreviewRow[];
}

export interface WsError {
  code: string;
  message: string;
}

export const isWsError = (error: unknown): error is WsError =>
  typeof error === "object" &&
  error !== null &&
  typeof (error as WsError).code === "string";
