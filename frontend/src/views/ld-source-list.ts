// Tab "Quellgeräte": which device serves which logical device, which devices
// are free, which is offline. Read-only basis; the Verbinden action on free
// devices follows in milestone 2.
import {
  mdiAlertCircleOutline,
  mdiCheckCircleOutline,
  mdiOpenInNew,
  mdiPowerPlugOutline,
} from "@mdi/js";
import { css, html, LitElement, nothing } from "lit";
import { property } from "lit/decorators.js";
import {
  fireInternal,
  isDefined,
  navigate,
  renderIconButton,
  renderSvgIcon,
  defineElement,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import {
  deviceOnline,
  displayDeviceName,
  lastDeviceId,
  roleName,
  rolesUsingDevice,
  sourceDevices,
} from "../model";
import { fallbackStyles } from "../styles";
import type {
  DeviceRegistryEntry,
  HomeAssistant,
  LogicalDeviceInfo,
} from "../types";
import type { RoleActionDetail } from "./ld-device-list";

declare global {
  interface HTMLElementTagNameMap {
    "ld-source-list": LdSourceList;
  }
}

@defineElement("ld-source-list")
export class LdSourceList extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ type: Boolean, reflect: true }) public narrow = false;

  @property({ attribute: false }) public roles: LogicalDeviceInfo[] = [];

  @property() public entryId?: string;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  protected render() {
    const t = this.localize;
    const devices = sourceDevices(this.hass, this.roles, this.entryId);
    if (!devices.length) {
      return html`<div class="empty">
        ${renderSvgIcon(mdiPowerPlugOutline, { class: "empty-icon" })}
        <div class="empty-title">${t("empty.sources_title")}</div>
        <div class="secondary empty-body">${t("empty.sources_body")}</div>
      </div>`;
    }
    const rows = devices.map((device) => this._renderRow(device));
    return html`
      ${this.narrow
        ? isDefined("ha-card")
          ? html`<ha-card>${rows}</ha-card>`
          : html`<div class="card">${rows}</div>`
        : html`<div class="table" role="table">
            <div class="header" role="row">
              <span role="columnheader">${t("col.name")}</span>
              <span role="columnheader">${t("col.area")}</span>
              <span role="columnheader">${t("col.status")}</span>
              <span role="columnheader">${t("col.used_by")}</span>
              <span></span>
            </div>
            ${rows}
          </div>`}
      <p class="secondary footer">${t("source.footer")}</p>
    `;
  }

  private _renderRow(device: DeviceRegistryEntry) {
    const t = this.localize;
    const online = deviceOnline(this.hass, device.id);
    const users = rolesUsingDevice(this.roles, device.id);
    const lastUser = users.length
      ? undefined
      : this.roles.find((role) => lastDeviceId(role) === device.id);
    const area = device.area_id ? this.hass.areas[device.area_id]?.name : undefined;
    const usedBy = users.length
      ? users.map(
          (role, index) =>
            html`${index ? ", " : ""}<a
                href="/logical-devices/device/${role.id}"
                @click=${(ev: MouseEvent) => {
                  ev.preventDefault();
                  ev.stopPropagation();
                  fireInternal<RoleActionDetail>(this, "ld-action", {
                    action: "details",
                    roleId: role.id,
                  });
                }}
                >${roleName(this.hass, role, t)}</a
              >`,
        )
      : html`<span class="chip">${t("source.free")}</span>
          ${lastUser
            ? html`<span class="secondary"
                >${t("source.last_used_by", {
                  name: roleName(this.hass, lastUser, t),
                })}</span
              >`
            : nothing}`;
    const status = html`<span class="status ${online ? "online" : "offline"}">
      ${renderSvgIcon(online ? mdiCheckCircleOutline : mdiAlertCircleOutline, { size: 20 })}
      ${t(online ? "source.available" : "source.unavailable")}
    </span>`;
    const open = (ev: Event) => {
      ev.stopPropagation();
      navigate(`/config/devices/device/${device.id}`);
    };
    if (this.narrow) {
      return html`<div class="mrow" @click=${open}>
        <span class="mtext">
          <span class="nowrap">${displayDeviceName(device)}</span>
          <span class="secondary nowrap">${area ? `${area} · ` : ""}${usedBy}</span>
        </span>
        ${status}
      </div>`;
    }
    return html`<div class="row" role="row" @click=${open}>
      <span class="nowrap name" role="cell">${displayDeviceName(device)}</span>
      <span class="nowrap" role="cell">${area ?? t("value.unknown")}</span>
      <span role="cell">${status}</span>
      <span class="used nowrap" role="cell">${usedBy}</span>
      <span class="actions" role="cell"
        >${renderIconButton({
          path: mdiOpenInNew,
          label: t("action.open_device_page"),
          onClick: open,
        })}</span
      >
    </div>`;
  }

  static styles = [
    ...fallbackStyles,
    css`
      :host {
        display: block;
      }
      .table {
        display: flex;
        flex-direction: column;
        padding: 0 16px;
      }
      .header,
      .row {
        display: grid;
        grid-template-columns: minmax(160px, 1fr) 160px 180px minmax(200px, 2fr) 56px;
        align-items: center;
        column-gap: 8px;
        padding: 0 8px;
        border-bottom: 1px solid var(--divider-color);
      }
      .header {
        height: 48px;
        color: var(--secondary-text-color);
        font-weight: var(--ha-font-weight-medium, 500);
      }
      .row {
        min-height: 56px;
        cursor: pointer;
      }
      .row:hover {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04);
      }
      .status {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        white-space: nowrap;
      }
      .status.online {
        color: var(--secondary-text-color);
      }
      .status.offline {
        color: var(--warning-color);
      }
      .used {
        display: flex;
        align-items: center;
        gap: 8px;
      }
      .used a {
        text-decoration: none;
      }
      .used a:hover {
        text-decoration: underline;
      }
      .actions {
        display: flex;
        justify-content: flex-end;
      }
      .footer {
        padding: 16px 24px;
        margin: 0;
      }
      ha-card,
      .card {
        margin: 8px 16px 0;
        overflow: hidden;
      }
      .mrow {
        display: flex;
        align-items: center;
        gap: 12px;
        min-height: 64px;
        padding: 8px 16px;
        border-bottom: 1px solid var(--divider-color);
        cursor: pointer;
      }
      .mrow:last-child {
        border-bottom: none;
      }
      .mtext {
        flex: 1 1 auto;
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .empty {
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        gap: 12px;
        padding: 64px 16px;
      }
      .empty-icon {
        --mdc-icon-size: 64px;
        width: 64px;
        height: 64px;
        color: var(--secondary-text-color);
      }
      .empty-title {
        font-size: var(--ha-font-size-xl, 20px);
      }
      .empty-body {
        max-width: 420px;
        font-size: var(--ha-font-size-m, 14px);
      }
    `,
  ];
}
