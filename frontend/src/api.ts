// The logical_devices/* WebSocket commands and the two Home Assistant registry
// commands the panel uses.
import type {
  BindPreviewResult,
  CreateResult,
  HomeAssistant,
  ListResult,
  ProxySpec,
} from "./types";

export const fetchList = (hass: HomeAssistant) =>
  hass.callWS<ListResult>({ type: "logical_devices/list" });

export const subscribeUpdates = (
  hass: HomeAssistant,
  callback: () => void,
) =>
  hass.connection.subscribeMessage<{ event: string }>(
    (message) => {
      if (message.event === "updated") {
        callback();
      }
    },
    { type: "logical_devices/subscribe" },
  );

export const createDevice = (
  hass: HomeAssistant,
  params: { name: string; area_id?: string | null; proxies: ProxySpec[] },
) =>
  hass.callWS<CreateResult>({
    type: "logical_devices/device/create",
    name: params.name,
    ...(params.area_id ? { area_id: params.area_id } : {}),
    proxies: params.proxies,
  });

export const deleteDevice = (hass: HomeAssistant, logicalDeviceId: string) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/device/delete",
    logical_device_id: logicalDeviceId,
  });

export const previewBinding = (
  hass: HomeAssistant,
  logicalDeviceId: string,
  backingDeviceId: string,
) =>
  hass.callWS<BindPreviewResult>({
    type: "logical_devices/device/bind_preview",
    logical_device_id: logicalDeviceId,
    backing_device_id: backingDeviceId,
  });

export const bindDevice = (
  hass: HomeAssistant,
  logicalDeviceId: string,
  bindings: Record<string, string | null>,
) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/device/bind",
    logical_device_id: logicalDeviceId,
    bindings,
  });

export const unbindDevice = (hass: HomeAssistant, logicalDeviceId: string) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/device/unbind",
    logical_device_id: logicalDeviceId,
  });

export const createProxy = (
  hass: HomeAssistant,
  params: {
    logical_device_id: string;
    backing_entity_id: string;
    running_total: boolean;
    bound: boolean;
  },
) =>
  hass.callWS<{ proxy_id: string }>({
    type: "logical_devices/proxy/create",
    ...params,
  });

export const rebindProxy = (
  hass: HomeAssistant,
  proxyId: string,
  backingEntityId: string,
) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/proxy/rebind",
    proxy_id: proxyId,
    backing_entity_id: backingEntityId,
  });

export const unbindProxy = (hass: HomeAssistant, proxyId: string) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/proxy/unbind",
    proxy_id: proxyId,
  });

export const deleteProxy = (hass: HomeAssistant, proxyId: string) =>
  hass.callWS<Record<string, never>>({
    type: "logical_devices/proxy/delete",
    proxy_id: proxyId,
  });

/** Home Assistant's own entity registry update (name, entity ID, ...). */
export const updateEntityRegistryEntry = (
  hass: HomeAssistant,
  entityId: string,
  changes: { name?: string | null; new_entity_id?: string; icon?: string | null },
) =>
  hass.callWS<unknown>({
    type: "config/entity_registry/update",
    entity_id: entityId,
    ...changes,
  });

/** Home Assistant's own device registry update (name, area). */
export const updateDeviceRegistryEntry = (
  hass: HomeAssistant,
  deviceId: string,
  changes: { name_by_user?: string | null; area_id?: string | null },
) =>
  hass.callWS<unknown>({
    type: "config/device_registry/update",
    device_id: deviceId,
    ...changes,
  });
