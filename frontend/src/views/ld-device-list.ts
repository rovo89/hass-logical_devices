// Tab "Logische Geräte": a CSS-grid table on desktop, a two-line list on
// narrow screens. Fires "ld-action" {action, roleId} for everything that is
// not a toggle.
import {
  mdiAlertCircleOutline,
  mdiDelete,
  mdiInformationOutline,
  mdiLinkVariant,
  mdiLinkVariantMinus,
  mdiLinkVariantOff,
  mdiOpenInNew,
  mdiPencil,
  mdiSigma,
  mdiSwapHorizontal,
} from "@mdi/js";
import { css, html, LitElement, nothing, type TemplateResult } from "lit";
import { property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import "../components/ld-menu";
import type { MenuItem } from "../components/ld-menu";
import {
  fireInternal,
  isDefined,
  renderButton,
  renderSpinner,
  renderSvgIcon,
  renderSwitch,
  defineElement,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import {
  boundProxies,
  controlProxy,
  deviceName,
  formatValue,
  isToggleProxy,
  isUnavailableState,
  lastDeviceId,
  lastKind,
  measurementProxies,
  roleArea,
  roleName,
  roleStatus,
  sourceDeviceIds,
  stateOf,
  type RoleStatus,
} from "../model";
import { fallbackStyles } from "../styles";
import type { HomeAssistant, LogicalDeviceInfo, ProxyInfo } from "../types";

export type RoleAction =
  | "details"
  | "edit"
  | "connect"
  | "change-source-device"
  | "disconnect"
  | "device-page"
  | "delete";

export interface RoleActionDetail {
  action: RoleAction;
  roleId: string;
}

declare global {
  interface HTMLElementTagNameMap {
    "ld-device-list": LdDeviceList;
  }
}

const STATUS_ICONS: Record<Exclude<RoleStatus, "pending">, string> = {
  connected: mdiLinkVariant,
  partial: mdiLinkVariantMinus,
  unavailable: mdiAlertCircleOutline,
  not_connected: mdiLinkVariantOff,
};

const INTERACTIVE =
  "a, button, input, label, ha-button, ha-switch, ha-entity-toggle, ld-menu, ha-dropdown, ha-icon-button";

@defineElement("ld-device-list")
export class LdDeviceList extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ type: Boolean, reflect: true }) public narrow = false;

  @property({ attribute: false }) public roles: LogicalDeviceInfo[] = [];

  @property({ attribute: false }) public pending: Record<string, unknown> = {};

  @property({ attribute: false }) public localize!: LocalizeFunc;

  protected render() {
    return this.narrow ? this._renderList() : this._renderTable();
  }

  // --- desktop ------------------------------------------------------------------

  private _renderTable() {
    const t = this.localize;
    return html`<div class="table" role="table">
      <div class="header" role="row">
        <span></span>
        <span role="columnheader">${t("col.name")}</span>
        <span role="columnheader">${t("col.status")}</span>
        <span role="columnheader">${t("col.source_device")}</span>
        <span role="columnheader">${t("col.state")}</span>
        <span role="columnheader">${t("col.measurements")}</span>
        <span></span>
      </div>
      ${this.roles.map((role) => this._renderRow(role))}
    </div>`;
  }

  private _renderRow(role: LogicalDeviceInfo) {
    const t = this.localize;
    const status = roleStatus(this.hass, role, role.id in this.pending);
    const name = roleName(this.hass, role, t);
    const second = this._secondLine(role, status);
    const statusLabel = t(`status.${status}`);
    const source = this._sourceText(role, status);
    const dim = status === "pending" || status === "not_connected";
    return html`<div
      class="row ${classMap({ "two-lines": !!second })}"
      role="row"
      @click=${(ev: MouseEvent) => this._rowClick(ev, role)}
    >
      <span class="status-icon ${status}">${this._statusIcon(status)}</span>
      <span class="name" role="cell">
        <a
          href="/logical-devices/device/${role.id}"
          class="nowrap"
          title=${name}
          @click=${(ev: MouseEvent) => {
            ev.preventDefault();
            this._action("details", role);
          }}
          >${name}</a
        >
        ${second
          ? html`<span class="secondary nowrap ${second.class}" title=${second.text}
              >${second.text}</span
            >`
          : nothing}
      </span>
      <span class="status-text nowrap ${status}" title=${statusLabel} role="cell"
        >${statusLabel}</span
      >
      <span class="source nowrap" title=${source} role="cell">${source}</span>
      <span class="state" role="cell">${this._renderControl(role, status)}</span>
      <span class="measurements nowrap ${classMap({ dimmed: dim })}" role="cell"
        >${this._renderMeasurements(role, 2)}</span
      >
      <span class="actions" role="cell">
        ${status === "not_connected"
          ? renderButton({
              label: t("action.connect"),
              appearance: "plain",
              onClick: (ev) => {
                ev.stopPropagation();
                this._action("connect", role);
              },
            })
          : nothing}
        <ld-menu
          .items=${this._menuItems(role, status)}
          .label=${t("common.menu")}
          @menu-action=${(ev: CustomEvent<{ id: string }>) =>
            this._action(ev.detail.id as RoleAction, role)}
        ></ld-menu>
      </span>
    </div>`;
  }

  // --- narrow -------------------------------------------------------------------

  private _renderList() {
    const t = this.localize;
    const rows = this.roles.map((role) => {
      const status = roleStatus(this.hass, role, role.id in this.pending);
      const name = roleName(this.hass, role, t);
      const second = this._mobileSecondLine(role, status);
      return html`<div
        class="mrow"
        role="link"
        tabindex="0"
        @click=${(ev: MouseEvent) => this._rowClick(ev, role)}
        @keydown=${(ev: KeyboardEvent) => {
          if (ev.key === "Enter" && ev.target === ev.currentTarget) {
            this._action("details", role);
          }
        }}
      >
        <span class="status-icon ${status}">${this._statusIcon(status)}</span>
        <span class="mtext">
          <span class="mname nowrap" title=${name}>${name}</span>
          <span
            class="secondary nowrap ${status === "unavailable" ? "warning-text" : ""}"
            title=${second}
            >${second}</span
          >
        </span>
        <span class="mtrailing">
          ${status === "not_connected"
            ? renderButton({
                label: t("action.connect"),
                appearance: "plain",
                onClick: (ev) => {
                  ev.stopPropagation();
                  this._action("connect", role);
                },
              })
            : this._renderControl(role, status, true)}
        </span>
      </div>`;
    });
    return isDefined("ha-card")
      ? html`<ha-card>${rows}</ha-card>`
      : html`<div class="card">${rows}</div>`;
  }

  private _mobileSecondLine(role: LogicalDeviceInfo, status: RoleStatus) {
    const t = this.localize;
    const sources = sourceDeviceIds(role)
      .map((id) => deviceName(this.hass, id, t("device.unknown")))
      .join(", ");
    switch (status) {
      case "pending":
        return t("status.pending");
      case "unavailable":
        return t("status.device_unavailable", {
          device: this._unavailableDevice(role) ?? sources,
        });
      case "not_connected": {
        const last = lastDeviceId(role);
        return last
          ? `${t("status.not_connected")} · ${t(
              lastKind(role) === "template"
                ? "status.template_short"
                : "status.last_short",
              { device: deviceName(this.hass, last, t("device.unknown")) },
            )}`
          : t("status.not_connected");
      }
      case "partial":
        return `${t("status.partial")} · ${sources}`;
      default: {
        const first = measurementProxies(this.hass, role)[0];
        const value = first
          ? formatValue(this.hass, first.entity_id, t)
          : undefined;
        return value ? `${sources} · ${value}` : sources;
      }
    }
  }

  // --- shared cells -------------------------------------------------------------

  private _statusIcon(status: RoleStatus) {
    return status === "pending"
      ? renderSpinner(20)
      : renderSvgIcon(STATUS_ICONS[status]);
  }

  private _secondLine(
    role: LogicalDeviceInfo,
    status: RoleStatus,
  ): { text: string; class: string } | undefined {
    const t = this.localize;
    if (status === "unavailable") {
      const device =
        this._unavailableDevice(role) ??
        sourceDeviceIds(role)
          .map((id) => deviceName(this.hass, id, t("device.unknown")))
          .join(", ");
      return {
        text: t("status.device_unavailable", { device }),
        class: "warning-text",
      };
    }
    const area = roleArea(this.hass, role);
    return area ? { text: area, class: "" } : undefined;
  }

  /** The source device whose entity is unavailable or missing. */
  private _unavailableDevice(role: LogicalDeviceInfo): string | undefined {
    const proxy = boundProxies(role).find(
      (p) =>
        !p.resolved_backing_entity_id ||
        isUnavailableState(stateOf(this.hass, p.entity_id)),
    );
    return proxy?.backing_device_id
      ? deviceName(this.hass, proxy.backing_device_id, undefined)
      : undefined;
  }

  private _sourceText(role: LogicalDeviceInfo, status: RoleStatus): string {
    const t = this.localize;
    if (status === "not_connected") {
      const last = lastDeviceId(role);
      return last
        ? t(lastKind(role) === "template" ? "status.template" : "status.last", {
            device: deviceName(this.hass, last, t("device.unknown")),
          })
        : t("value.unknown");
    }
    const names = sourceDeviceIds(role).map((id) =>
      deviceName(this.hass, id, t("device.unknown")),
    );
    if (names.length) {
      return names.join(", ");
    }
    // While a change is being applied the list data may still be the old one.
    const last = status === "pending" ? lastDeviceId(role) : undefined;
    return last ? deviceName(this.hass, last, t("device.unknown")) : t("value.unknown");
  }

  /**
   * The state cell: the toggle (or the state text of other controls) only
   * while it is usable. Not connected, unavailable and pending rows leave it
   * empty, the status column explains why.
   */
  private _renderControl(
    role: LogicalDeviceInfo,
    status: RoleStatus,
    narrow = false,
  ): TemplateResult | string {
    const t = this.localize;
    const control = controlProxy(role);
    if (!control) {
      return narrow ? "" : t("value.unknown");
    }
    const state = stateOf(this.hass, control.entity_id);
    if (
      (status !== "connected" && status !== "partial") ||
      state === undefined ||
      state.state === "unavailable"
    ) {
      return "";
    }
    if (!isToggleProxy(control)) {
      return html`<span class="nowrap">${formatValue(this.hass, control.entity_id, t)}</span>`;
    }
    const label = t("action.toggle_label", { name: roleName(this.hass, role, t) });
    if (isDefined("ha-entity-toggle")) {
      return html`<ha-entity-toggle
        .stateObj=${state}
        title=${label}
        @click=${(ev: Event) => ev.stopPropagation()}
      ></ha-entity-toggle>`;
    }
    return renderSwitch({
      checked: state.state === "on",
      label,
      onChange: (checked) => this._toggle(control, checked),
    });
  }

  private _renderMeasurements(role: LogicalDeviceInfo, max: number) {
    const t = this.localize;
    const proxies = measurementProxies(this.hass, role).slice(0, max);
    const unknown = t("value.unknown");
    const values = proxies.map((proxy) => formatValue(this.hass, proxy.entity_id, t));
    if (!proxies.length || values.every((value) => value === unknown)) {
      return unknown;
    }
    return proxies.map(
      (proxy, index) =>
        html`${index ? " · " : ""}${proxy.running_total && values[index] !== unknown
          ? renderSvgIcon(mdiSigma, { class: "sigma", title: t("entity.running_total") })
          : nothing}${values[index]}`,
    );
  }

  private _menuItems(role: LogicalDeviceInfo, status: RoleStatus): MenuItem[] {
    const t = this.localize;
    const anyBound = boundProxies(role).length > 0;
    return [
      { id: "details", label: t("action.details"), iconPath: mdiInformationOutline },
      {
        id: "edit",
        label: t("action.edit"),
        iconPath: mdiPencil,
        disabled: !role.device_id,
      },
      status === "not_connected"
        ? { id: "connect", label: t("action.connect_ellipsis"), iconPath: mdiLinkVariant }
        : {
            id: "change-source-device",
            label: t("action.change_source_device"),
            iconPath: mdiSwapHorizontal,
          },
      ...(anyBound
        ? [{ id: "disconnect", label: t("action.disconnect"), iconPath: mdiLinkVariantOff }]
        : []),
      { id: "device-page", label: t("action.open_device_page"), iconPath: mdiOpenInNew },
      { id: "divider", label: "", divider: true },
      { id: "delete", label: t("action.delete"), iconPath: mdiDelete, danger: true },
    ];
  }

  // --- behaviour ----------------------------------------------------------------

  private _rowClick(ev: MouseEvent, role: LogicalDeviceInfo) {
    if (ev.defaultPrevented) {
      return;
    }
    const row = ev.currentTarget as HTMLElement;
    const interactive = ev
      .composedPath()
      .some(
        (node) =>
          node instanceof Element &&
          node !== row &&
          row.contains(node) &&
          node.matches(INTERACTIVE),
      );
    if (interactive) {
      return;
    }
    ev.preventDefault();
    this._action("details", role);
  }

  private _action(action: RoleAction, role: LogicalDeviceInfo) {
    fireInternal<RoleActionDetail>(this, "ld-action", { action, roleId: role.id });
  }

  private async _toggle(proxy: ProxyInfo, on: boolean) {
    if (!proxy.entity_id) {
      return;
    }
    await this.hass.callService(proxy.platform, on ? "turn_on" : "turn_off", {
      entity_id: proxy.entity_id,
    });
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
        /* The name gets the most room; status, source and readings share the
           rest and keep a width that fits their usual text. */
        grid-template-columns:
          40px minmax(200px, 3fr) minmax(128px, 1fr) minmax(136px, 1.4fr) 72px
          minmax(132px, 1.2fr) 160px;
        align-items: center;
        column-gap: 8px;
        border-bottom: 1px solid var(--divider-color);
      }
      .header {
        height: 48px;
        color: var(--secondary-text-color);
        font-size: var(--ha-font-size-m, 14px);
        font-weight: var(--ha-font-weight-medium, 500);
        padding: 0 8px;
      }
      .row {
        min-height: 56px;
        padding: 4px 8px;
        cursor: pointer;
        border-radius: 0;
      }
      .row.two-lines {
        min-height: 64px;
      }
      .row:hover {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04);
      }
      .row:last-child {
        border-bottom: none;
      }
      .status-icon {
        display: flex;
        align-items: center;
        justify-content: center;
        color: var(--secondary-text-color);
      }
      .status-icon.connected {
        color: var(--primary-color);
      }
      .status-icon.partial,
      .status-icon.unavailable,
      .status-text.partial,
      .status-text.unavailable {
        color: var(--warning-color);
      }
      .status-icon.not_connected,
      .status-text.not_connected {
        color: var(--secondary-text-color);
      }
      .status-text.pending {
        color: var(--secondary-text-color);
      }
      .name {
        display: flex;
        flex-direction: column;
        min-width: 0;
      }
      .name a {
        color: var(--primary-text-color);
        text-decoration: none;
        font-size: var(--ha-font-size-m, 14px);
      }
      .name a:hover {
        text-decoration: underline;
      }
      .name a:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
        border-radius: 4px;
      }
      .state {
        display: flex;
        align-items: center;
        justify-content: center;
      }
      .measurements {
        display: flex;
        align-items: center;
        gap: 2px;
        min-width: 0;
      }
      .actions {
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: 4px;
      }
      ha-switch {
        --ha-switch-width: 38px;
        --ha-switch-size: 20px;
        --ha-switch-thumb-size: 14px;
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
        outline: 2px solid var(--primary-color);
        outline-offset: -2px;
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
      /* The status sentence may take two lines on a phone. */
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
        min-width: 48px;
        justify-content: flex-end;
      }
    `,
  ];
}
