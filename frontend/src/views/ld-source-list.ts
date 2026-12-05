// Tab "Quellgeräte": which device serves which logical device, which devices
// are free, which is offline. A CSS-grid table on desktop, a two-line list on
// narrow screens. Fires "ld-action" {action: "details", roleId} for the role
// links and "ld-source-action" for connecting a free device and for creating
// the first logical device from the empty state.
import {
  mdiAlertCircleOutline,
  mdiCheckCircleOutline,
  mdiOpenInNew,
  mdiPowerPlugOutline,
} from "@mdi/js";
import { css, html, LitElement, nothing, type TemplateResult } from "lit";
import { property } from "lit/decorators.js";
import {
  fireInternal,
  isDefined,
  navigate,
  renderButton,
  renderIconButton,
  renderSvgIcon,
  defineElement,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import {
  deviceOnline,
  displayDeviceName,
  roleName,
  rolesLastUsingDevice,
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

export type SourceActionDetail =
  | { action: "connect"; deviceId: string }
  | { action: "create" };

declare global {
  interface HTMLElementTagNameMap {
    "ld-source-list": LdSourceList;
  }
}

interface SourceRow {
  device: DeviceRegistryEntry;
  name: string;
  area: string | undefined;
  online: boolean;
  /** Roles bound to the device; none means the device is free. */
  users: LogicalDeviceInfo[];
  /** Disconnected roles that used the device before (free devices only). */
  lastUsers: LogicalDeviceInfo[];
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
        ${renderButton({
          label: t("fab.create"),
          appearance: "accent",
          onClick: () =>
            fireInternal<SourceActionDetail>(this, "ld-source-action", {
              action: "create",
            }),
        })}
      </div>`;
    }
    const rows = devices.map((device) => this._row(device));
    return html`
      ${this.narrow
        ? this._renderList(rows)
        : html`<div class="table" role="table">
            <div class="header" role="row">
              <span role="columnheader">${t("col.name")}</span>
              <span role="columnheader">${t("col.area")}</span>
              <span role="columnheader">${t("col.status")}</span>
              <span role="columnheader">${t("col.used_by")}</span>
              <span></span>
            </div>
            ${rows.map((row) => this._renderRow(row))}
          </div>`}
      <p class="secondary footer">${t("source.footer")}</p>
    `;
  }

  private _row(device: DeviceRegistryEntry): SourceRow {
    const users = rolesUsingDevice(this.roles, device.id);
    return {
      device,
      name: displayDeviceName(device),
      area: device.area_id ? this.hass.areas[device.area_id]?.name : undefined,
      online: deviceOnline(this.hass, device.id),
      users,
      lastUsers: users.length
        ? []
        : rolesLastUsingDevice(this.roles, device.id),
    };
  }

  // --- shared cells -------------------------------------------------------------

  private _roleNames(roles: LogicalDeviceInfo[]) {
    return roles.map((role) => roleName(this.hass, role, this.localize));
  }

  /** "Frei" and, when a disconnected role used the device, "zuletzt: …". */
  private _lastUsedText(row: SourceRow): string | undefined {
    return row.lastUsers.length
      ? this.localize("source.last_used_by", {
          name: this._roleNames(row.lastUsers).join(", "),
        })
      : undefined;
  }

  /** The plain text of the usage cell, for tooltips. */
  private _usageText(row: SourceRow): string {
    if (row.users.length) {
      return this._roleNames(row.users).join(", ");
    }
    return [this.localize("source.free"), this._lastUsedText(row)]
      .filter(Boolean)
      .join(" · ");
  }

  private _roleLink(role: LogicalDeviceInfo) {
    return html`<a
      href="/logical-devices/device/${role.id}"
      @click=${(ev: MouseEvent) => {
        ev.preventDefault();
        ev.stopPropagation();
        fireInternal<RoleActionDetail>(this, "ld-action", {
          action: "details",
          roleId: role.id,
        });
      }}
      >${roleName(this.hass, role, this.localize)}</a
    >`;
  }

  /** Role links, or "Frei" (a chip on desktop) with the last user. */
  private _renderUsage(row: SourceRow, chip: boolean): TemplateResult {
    const t = this.localize;
    if (row.users.length) {
      return html`${row.users.map(
        (role, index) => html`${index ? ", " : ""}${this._roleLink(role)}`,
      )}`;
    }
    const last = this._lastUsedText(row);
    if (!chip) {
      return html`${[t("source.free"), last].filter(Boolean).join(" · ")}`;
    }
    return html`<span class="chip">${t("source.free")}</span>${last
      ? html` <span class="secondary last">${last}</span>`
      : nothing}`;
  }

  private _renderConnect(row: SourceRow) {
    const t = this.localize;
    return renderButton({
      label: t("action.connect_ellipsis"),
      appearance: "plain",
      title: t("connect.title_from_source", { device: row.name }),
      onClick: (ev) => {
        ev.stopPropagation();
        fireInternal<SourceActionDetail>(this, "ld-source-action", {
          action: "connect",
          deviceId: row.device.id,
        });
      },
    });
  }

  private _openDevicePage = (ev: Event, row: SourceRow) => {
    ev.preventDefault();
    ev.stopPropagation();
    navigate(`/config/devices/device/${row.device.id}`);
  };

  // --- desktop ------------------------------------------------------------------

  private _renderRow(row: SourceRow) {
    const t = this.localize;
    const free = row.users.length === 0;
    const statusLabel = t(row.online ? "source.available" : "source.unavailable");
    const area = row.area ?? t("value.unknown");
    return html`<div
      class="row"
      role="row"
      @click=${(ev: Event) => this._openDevicePage(ev, row)}
    >
      <span class="name" role="cell">
        <a
          href="/config/devices/device/${row.device.id}"
          class="nowrap"
          title=${row.name}
          @click=${(ev: Event) => this._openDevicePage(ev, row)}
          >${row.name}</a
        >
      </span>
      <span class="nowrap" title=${area} role="cell">${area}</span>
      <span role="cell">
        <span
          class="status ${row.online ? "online" : "offline"}"
          title=${statusLabel}
        >
          ${renderSvgIcon(row.online ? mdiCheckCircleOutline : mdiAlertCircleOutline, {
            size: 20,
          })}
          ${statusLabel}
        </span>
      </span>
      <span class="used nowrap" title=${this._usageText(row)} role="cell"
        >${this._renderUsage(row, true)}</span
      >
      <span class="actions" role="cell">
        ${free ? this._renderConnect(row) : nothing}
        ${renderIconButton({
          path: mdiOpenInNew,
          label: t("action.open_device_page"),
          onClick: (ev) => this._openDevicePage(ev, row),
        })}
      </span>
    </div>`;
  }

  // --- narrow -------------------------------------------------------------------

  private _renderList(rows: SourceRow[]) {
    const t = this.localize;
    const items = rows.map((row) => {
      const statusLabel = t(row.online ? "source.available" : "source.unavailable");
      const secondText = [
        row.online ? undefined : statusLabel,
        row.area,
        this._usageText(row),
      ]
        .filter(Boolean)
        .join(" · ");
      return html`<div
        class="mrow"
        role="link"
        tabindex="0"
        @click=${(ev: Event) => this._openDevicePage(ev, row)}
        @keydown=${(ev: KeyboardEvent) => {
          if (ev.key === "Enter" && ev.target === ev.currentTarget) {
            this._openDevicePage(ev, row);
          }
        }}
      >
        <span class="status-icon ${row.online ? "online" : "offline"}" title=${statusLabel}
          >${renderSvgIcon(row.online ? mdiCheckCircleOutline : mdiAlertCircleOutline)}</span
        >
        <span class="mtext">
          <span class="mname nowrap" title=${row.name}>${row.name}</span>
          <span class="secondary" title=${secondText}>
            ${row.online
              ? nothing
              : html`<span class="warning-text">${statusLabel}</span> · `}${row.area
              ? `${row.area} · `
              : ""}${this._renderUsage(row, false)}
          </span>
        </span>
        ${row.users.length === 0
          ? html`<span class="mtrailing">${this._renderConnect(row)}</span>`
          : nothing}
      </div>`;
    });
    return isDefined("ha-card")
      ? html`<ha-card>${items}</ha-card>`
      : html`<div class="card">${items}</div>`;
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
        /* Name, area and usage share the width (long text is ellipsized and
           has a tooltip); the status text and the "Verbinden…" button with
           the device page icon keep what they need. */
        grid-template-columns:
          minmax(120px, 1.1fr) minmax(72px, 0.8fr) 148px minmax(160px, 2fr)
          156px;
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
        padding-top: 4px;
        padding-bottom: 4px;
        cursor: pointer;
      }
      .row:hover {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04);
      }
      .row:last-child {
        border-bottom: none;
      }
      .name {
        display: flex;
        min-width: 0;
      }
      .name a {
        color: var(--primary-text-color);
        text-decoration: none;
      }
      .name a:hover {
        text-decoration: underline;
      }
      .name a:focus-visible,
      .used a:focus-visible,
      .mrow:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
        border-radius: 4px;
      }
      .status {
        display: flex;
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
      /* Inline content, so that one ellipsis covers links, chip and note. */
      .used {
        display: block;
        min-width: 0;
      }
      .used a,
      .mtext a {
        text-decoration: none;
      }
      .used a:hover,
      .mtext a:hover {
        text-decoration: underline;
      }
      .used .chip {
        vertical-align: middle;
        margin-right: 4px;
      }
      .used .last {
        vertical-align: middle;
      }
      .actions {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: 4px;
      }
      .footer {
        padding: 16px 24px;
        margin: 0;
      }

      /* narrow list */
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
        padding: 8px 8px 8px 16px;
        border-bottom: 1px solid var(--divider-color);
        cursor: pointer;
      }
      .mrow:last-child {
        border-bottom: none;
      }
      .mrow:focus-visible {
        outline-offset: -2px;
      }
      .status-icon {
        display: flex;
        align-items: center;
        justify-content: center;
        color: var(--secondary-text-color);
      }
      .status-icon.offline {
        color: var(--warning-color);
      }
      .mtext {
        flex: 1 1 auto;
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .mname {
        font-size: var(--ha-font-size-m, 14px);
      }
      /* Usage and area may take two lines on a phone. */
      .mtext .secondary {
        white-space: normal;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
        line-height: 1.3;
      }
      .mtrailing {
        flex: none;
        display: flex;
        align-items: center;
        justify-content: flex-end;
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
