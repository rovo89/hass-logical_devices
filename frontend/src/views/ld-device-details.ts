// Details page of one logical device: the connection card and the entity list.
// Fires "ld-action" {action, roleId} and opens more-info for entity rows.
import {
  mdiAlertCircleOutline,
  mdiLinkVariant,
  mdiLinkVariantMinus,
  mdiLinkVariantOff,
  mdiOpenInNew,
  mdiSigma,
} from "@mdi/js";
import { css, html, LitElement, nothing } from "lit";
import { property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import {
  fireInternal,
  isDefined,
  renderButton,
  renderSpinner,
  renderSvgIcon,
  showMoreInfo,
  defineElement,
} from "../elements";
import { renderEntityIcon } from "../icons";
import type { LocalizeFunc } from "../localize";
import {
  deviceName,
  deviceOnline,
  entityShortName,
  lastDeviceId,
  lastKind,
  orderedProxies,
  roleStatus,
  sourceDeviceIds,
  sourceEntityName,
  stateOf,
  type RoleStatus,
} from "../model";
import { fallbackStyles } from "../styles";
import type { HomeAssistant, LogicalDeviceInfo, ProxyInfo } from "../types";
import type { RoleActionDetail } from "./ld-device-list";

declare global {
  interface HTMLElementTagNameMap {
    "ld-device-details": LdDeviceDetails;
  }
}

/** The display name of a proxy: its entity's, else its template entity's. */
export const proxyDisplayName = (
  hass: HomeAssistant,
  role: LogicalDeviceInfo,
  proxy: ProxyInfo,
): string =>
  proxy.entity_id && hass.states[proxy.entity_id]
    ? entityShortName(hass, proxy.entity_id, role.device_id)
    : entityShortName(hass, proxy.backing_entity_id, proxy.backing_device_id);

@defineElement("ld-device-details")
export class LdDeviceDetails extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ type: Boolean, reflect: true }) public narrow = false;

  @property({ attribute: false }) public logicalDevice!: LogicalDeviceInfo;

  @property({ type: Boolean }) public pending = false;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  protected render() {
    const status = roleStatus(this.hass, this.logicalDevice, this.pending);
    return html`
      <div class="page">
        ${this._card(this._renderConnection(status))}
        ${this._card(this._renderEntities())}
      </div>
    `;
  }

  private _card(content: unknown) {
    return isDefined("ha-card")
      ? html`<ha-card>${content}</ha-card>`
      : html`<div class="card">${content}</div>`;
  }

  private _renderConnection(status: RoleStatus) {
    const t = this.localize;
    const sources = sourceDeviceIds(this.logicalDevice);
    const sourceNames = sources
      .map((id) => deviceName(this.hass, id, t("device.unknown")))
      .join(", ");
    const last = lastDeviceId(this.logicalDevice);
    let line: string;
    let secondary: string | undefined;
    let icon = mdiLinkVariant;
    switch (status) {
      case "pending":
        line = t("status.pending");
        break;
      case "not_connected":
        line = t("status.not_connected");
        icon = mdiLinkVariantOff;
        secondary = last
          ? t(lastKind(this.logicalDevice) === "template" ? "status.template" : "status.last", {
              device: deviceName(this.hass, last, t("device.unknown")),
            })
          : undefined;
        break;
      case "unavailable":
        line = t("status.device_unavailable", { device: sourceNames });
        icon = mdiAlertCircleOutline;
        break;
      case "partial":
        line = t("status.partial_to", { device: sourceNames });
        icon = mdiLinkVariantMinus;
        break;
      default:
        line = t("status.connected_to", { device: sourceNames });
    }
    if (status === "connected" || status === "partial") {
      const device = sources[0] ? this.hass.devices[sources[0]] : undefined;
      const area = device?.area_id ? this.hass.areas[device.area_id]?.name : undefined;
      const online = sources[0] ? deviceOnline(this.hass, sources[0]) : false;
      secondary = [area, t(online ? "source.available" : "source.unavailable")]
        .filter(Boolean)
        .join(" · ");
    }
    const connected = status !== "not_connected" && status !== "pending";
    const pageDevice = sources[0] ?? last;
    return html`<div class="section-title">${t("card.connection")}</div>
      <div class="connection">
        <span class="status-icon ${status}"
          >${status === "pending" ? renderSpinner(24) : renderSvgIcon(icon)}</span
        >
        <div class="text">
          <div class="line">${line}</div>
          ${secondary ? html`<div class="secondary">${secondary}</div>` : nothing}
        </div>
      </div>
      <div class="actions">
        ${connected
          ? html`${renderButton({
              label: t("action.change_source_device"),
              appearance: "plain",
              onClick: () => this._action("change-source-device"),
            })}
            ${renderButton({
              label: t("action.disconnect"),
              appearance: "plain",
              onClick: () => this._action("disconnect"),
            })}`
          : renderButton({
              label: t("action.connect_ellipsis"),
              appearance: "accent",
              disabled: status === "pending",
              onClick: () => this._action("connect"),
            })}
        ${pageDevice
          ? renderButton({
              label: t("action.open_device_page"),
              appearance: "plain",
              variant: "neutral",
              iconPath: mdiOpenInNew,
              class: "device-page",
              onClick: () => this._action("source-device-page", pageDevice),
            })
          : nothing}
      </div>`;
  }

  private _renderEntities() {
    const t = this.localize;
    const proxies = orderedProxies(this.hass, this.logicalDevice);
    return html`<div class="section-title">
        ${t("card.entities", { count: proxies.length })}
      </div>
      <div class="entities">
        ${proxies.map((proxy) => this._renderEntityRow(proxy))}
      </div>`;
  }

  private _renderEntityRow(proxy: ProxyInfo) {
    const t = this.localize;
    const state = stateOf(this.hass, proxy.entity_id);
    const live = !!proxy.entity_id && state !== undefined;
    const name = proxyDisplayName(this.hass, this.logicalDevice, proxy);
    const backingId = proxy.resolved_backing_entity_id ?? proxy.backing_entity_id;
    const sourceDevice = deviceName(this.hass, proxy.backing_device_id, "");
    const sourceEntity = sourceEntityName(this.hass, backingId, proxy.backing_device_id);
    let second: string;
    let secondClass = "secondary";
    if (!proxy.bound) {
      second = t("entity.not_connected_last", {
        entity: [sourceDevice, sourceEntity].filter(Boolean).join(" "),
      });
    } else if (!proxy.resolved_backing_entity_id) {
      second = t("entity.source_missing", { entity_id: proxy.backing_entity_id });
      secondClass = "secondary warning-text";
    } else if (sourceDevice) {
      second = t("entity.source", { device: sourceDevice, entity: sourceEntity });
    } else {
      second = t("entity.source_no_device", { entity: sourceEntity });
    }
    return html`<div
      class="erow ${classMap({ dimmed: !live, clickable: live })}"
      role=${live ? "button" : "listitem"}
      tabindex=${live ? "0" : "-1"}
      @click=${() => live && showMoreInfo(this, proxy.entity_id!)}
      @keydown=${(ev: KeyboardEvent) => {
        if (live && (ev.key === "Enter" || ev.key === " ")) {
          ev.preventDefault();
          showMoreInfo(this, proxy.entity_id!);
        }
      }}
    >
      <span class="eicon"
        >${renderEntityIcon(proxy.entity_id ?? proxy.backing_entity_id, state ?? stateOf(this.hass, backingId))}</span
      >
      <span class="etext">
        <span class="ename">
          <span class="nowrap" title=${name}>${name}</span>
          ${proxy.running_total
            ? html`<span class="chip" title=${t("entity.running_total")}
                >${renderSvgIcon(mdiSigma)} ${t("entity.running_total")}</span
              >`
            : nothing}
        </span>
        <span class=${secondClass} title=${backingId}>${second}</span>
      </span>
      <span class="evalue nowrap"
        >${live ? this.hass.formatEntityState(state!) : renderSpinner(16)}</span
      >
    </div>`;
  }

  private _action(action: string, deviceId?: string) {
    fireInternal<RoleActionDetail & { deviceId?: string }>(this, "ld-action", {
      action: action as RoleActionDetail["action"],
      roleId: this.logicalDevice.id,
      deviceId,
    });
  }

  static styles = [
    ...fallbackStyles,
    css`
      :host {
        display: block;
      }
      .page {
        max-width: 1040px;
        margin: 0 auto;
        padding: 16px;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }
      .section-title {
        font-size: var(--ha-font-size-xl, 20px);
        font-weight: var(--ha-font-weight-normal, 400);
        line-height: 1.2;
        padding: 16px 16px 8px;
      }
      .connection {
        display: flex;
        align-items: center;
        gap: 16px;
        padding: 8px 16px;
      }
      .status-icon {
        display: flex;
        color: var(--secondary-text-color);
      }
      .status-icon.connected {
        color: var(--primary-color);
      }
      .status-icon.partial,
      .status-icon.unavailable {
        color: var(--warning-color);
      }
      .text {
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .line {
        font-size: var(--ha-font-size-l, 16px);
      }
      .actions {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: 8px;
        padding: 8px 8px 8px;
        border-top: 1px solid var(--divider-color);
        margin-top: 8px;
      }
      .device-page {
        margin-inline-end: auto;
      }
      .entities {
        display: flex;
        flex-direction: column;
        padding-bottom: 8px;
      }
      .erow {
        display: flex;
        align-items: center;
        gap: 16px;
        min-height: 64px;
        padding: 8px 16px;
      }
      .erow.clickable {
        cursor: pointer;
      }
      .erow.clickable:hover {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04);
      }
      .erow:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: -2px;
      }
      .eicon {
        display: flex;
        color: var(--state-icon-color, var(--secondary-text-color));
        width: 24px;
        justify-content: center;
      }
      .etext {
        flex: 1 1 auto;
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .ename {
        display: flex;
        align-items: center;
        gap: 8px;
        min-width: 0;
      }
      .evalue {
        flex: none;
        display: flex;
        align-items: center;
        max-width: 40%;
      }
    `,
  ];
}
