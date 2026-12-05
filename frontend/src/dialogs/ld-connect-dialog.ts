// Dialog "Verbinden": connect a logical device to a source device. Choosing a
// device fetches bind_preview; the mapping (one select per proxy) is adjustable
// and submitted as one device/bind batch. Opened from a source device (no
// roleId, but an initialDeviceId), the device is fixed and a logical-device
// picker comes first; choosing a logical device fetches the preview.
import { css, html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import { bindDevice, previewBinding } from "../api";
import {
  fireInternal,
  isDefined,
  renderButton,
  renderSpinner,
  showToast,
  defineElement,
} from "../elements";
import { renderEntityIcon } from "../icons";
import type { LocalizeFunc } from "../localize";
import {
  boundProxies,
  compareNames,
  deviceName,
  deviceOnline,
  displayDeviceName,
  entityShortName,
  isOwnDevice,
  lastDeviceId,
  lastKind,
  roleName,
  rolesUsingDevice,
  sameTypeDevices,
  sourceDeviceIds,
  stateOf,
} from "../model";
import { fallbackStyles } from "../styles";
import {
  isWsError,
  type BindPreviewRow,
  type HomeAssistant,
  type LogicalDeviceInfo,
  type ProxyInfo,
} from "../types";
import { proxyDisplayName } from "../views/ld-device-details";

const DISCONNECT = "__disconnect__";
const KEEP = "__keep__";

declare global {
  interface HTMLElementTagNameMap {
    "ld-connect-dialog": LdConnectDialog;
  }
}

@defineElement("ld-connect-dialog")
export class LdConnectDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  @property() public entryId?: string;

  /** The logical device to connect; unset when it is picked in the dialog. */
  @property() public roleId?: string;

  /** The live list, so the dialog sees changes made underneath it. */
  @property({ attribute: false }) public roles: LogicalDeviceInfo[] = [];

  /** Source device to start with (from the Quellgeräte tab). */
  @property() public initialDeviceId?: string;

  @state() private _open = true;

  @state() private _pickedRoleId?: string;

  @state() private _deviceId?: string;

  @state() private _preview?: BindPreviewRow[];

  @state() private _previewLoading = false;

  @state() private _previewError?: string;

  @state() private _selection: Record<string, string> = {};

  @state() private _submitting = false;

  @state() private _error?: string;

  @state() private _note?: string;

  private _generation = 0;

  private _previewRequest = 0;

  /** Opened from a source device: the logical device is chosen in the dialog. */
  private get _picksRole(): boolean {
    return this.roleId === undefined;
  }

  private get _activeRoleId(): string | undefined {
    return this.roleId ?? this._pickedRoleId;
  }

  private get _role(): LogicalDeviceInfo | undefined {
    return this.roles.find((role) => role.id === this._activeRoleId);
  }

  protected firstUpdated() {
    const role = this._role;
    this._generation = role ? this._sumGeneration(role) : 0;
    if (this.initialDeviceId) {
      this._selectDevice(this.initialDeviceId);
    }
  }

  protected willUpdate(changed: PropertyValues) {
    super.willUpdate(changed);
    if (
      changed.has("roles") &&
      this._activeRoleId !== undefined &&
      this._role === undefined &&
      this._open
    ) {
      // The logical device vanished underneath the dialog.
      this._open = false;
    }
  }

  private _sumGeneration(role: LogicalDeviceInfo) {
    return role.proxies.reduce((sum, proxy) => sum + proxy.binding_generation, 0);
  }

  protected render() {
    const role = this._role;
    const picksRole = this._picksRole;
    if (!picksRole && !role) {
      return nothing;
    }
    const t = this.localize;
    const title = this.initialDeviceId
      ? t("connect.title_from_source", {
          device: deviceName(this.hass, this.initialDeviceId, t("device.unknown")),
        })
      : role
        ? t("connect.title", { name: roleName(this.hass, role, t) })
        : t("action.connect");
    // From a source device the device cannot be changed: no suggestions, no picker.
    const deviceFixed = picksRole && !!this.initialDeviceId;
    const ownDevice =
      !!this._deviceId &&
      isOwnDevice(this.hass.devices[this._deviceId], this.entryId);
    const canSubmit =
      !!this._deviceId &&
      !ownDevice &&
      !!this._preview &&
      !this._previewLoading &&
      !this._previewError &&
      !this._submitting;

    return html`<ld-dialog
      .open=${this._open}
      .heading=${title}
      ?prevent-close=${this._submitting}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <div class="form">
        ${picksRole
          ? html`${deviceFixed && this._deviceId && !ownDevice
                ? html`<div class="secondary device-info top">
                    ${this._deviceInfo(role)}
                  </div>`
                : nothing}
              ${this._renderRolePicker()}
              ${role
                ? html`<div class="secondary current under">
                    ${this._currentLine(role)}
                  </div>`
                : nothing}`
          : nothing}
        ${role && !picksRole
          ? html`<div class="secondary current">${this._currentLine(role)}</div>`
          : nothing}
        ${role && !deviceFixed ? this._renderSuggestions(role) : nothing}
        ${deviceFixed ? nothing : this._renderDevicePicker()}
        ${!deviceFixed && this._deviceId && !ownDevice
          ? html`<div class="secondary device-info">${this._deviceInfo(role)}</div>`
          : nothing}
        ${ownDevice
          ? html`<div class="field-error">${t("connect.own_device")}</div>`
          : nothing}
        ${role && this._deviceId && !ownDevice ? this._renderMapping(role) : nothing}
        ${this._note ? html`<div class="note">${this._note}</div>` : nothing}
        ${this._error ? html`<div class="field-error">${this._error}</div>` : nothing}
      </div>
      ${renderButton({
        slot: "secondaryAction",
        label: t("common.cancel"),
        appearance: "plain",
        disabled: this._submitting,
        onClick: () => {
          this._open = false;
        },
      })}
      ${renderButton({
        slot: "primaryAction",
        label: t("action.connect"),
        appearance: "accent",
        loading: this._submitting,
        disabled: !canSubmit,
        class: "primary",
        onClick: () => role && this._submit(role),
      })}
    </ld-dialog>`;
  }

  private _currentLine(role: LogicalDeviceInfo): string {
    const t = this.localize;
    const sources = sourceDeviceIds(role);
    if (sources.length) {
      return t("connect.currently", {
        device: sources
          .map((id) => deviceName(this.hass, id, t("device.unknown")))
          .join(", "),
      });
    }
    const last = lastDeviceId(role);
    return last
      ? t("connect.currently_not", {
          device: deviceName(this.hass, last, t("device.unknown")),
        })
      : t("connect.currently_not_plain");
  }

  /** Last/template device first, then free devices of the same type, max 4. */
  private _suggestions(role: LogicalDeviceInfo): { id: string; label: string }[] {
    const t = this.localize;
    const current = sourceDeviceIds(role);
    const last = lastDeviceId(role);
    const reference = current[0] ?? last;
    const result: { id: string; label: string }[] = [];
    if (last && !current.includes(last) && this.hass.devices[last]) {
      const device = deviceName(this.hass, last);
      const free =
        rolesUsingDevice(this.roles, last).filter((r) => r.id !== role.id)
          .length === 0;
      result.push({
        id: last,
        label:
          lastKind(role) === "last"
            ? t("connect.chip_last", { device })
            : free
              ? t("connect.chip_free", { device })
              : device,
      });
    }
    const free = sameTypeDevices(this.hass, reference, this.entryId)
      .filter(
        (device) =>
          device.id !== last &&
          !current.includes(device.id) &&
          rolesUsingDevice(this.roles, device.id).length === 0,
      )
      .sort(
        (a, b) =>
          Number(deviceOnline(this.hass, b.id)) -
            Number(deviceOnline(this.hass, a.id)) ||
          compareNames(displayDeviceName(a), displayDeviceName(b)),
      );
    for (const device of free) {
      if (result.length >= 4) {
        break;
      }
      result.push({
        id: device.id,
        label: t("connect.chip_free", { device: displayDeviceName(device) }),
      });
    }
    return result;
  }

  private _renderSuggestions(role: LogicalDeviceInfo) {
    const suggestions = this._suggestions(role);
    if (!suggestions.length) {
      return nothing;
    }
    return html`<div class="suggestions">
      <span class="secondary">${this.localize("connect.suggestions")}</span>
      <div class="chips">
        ${suggestions.map(
          (item) =>
            html`<button
              type="button"
              class="chip ${this._deviceId === item.id ? "active" : ""}"
              @click=${() => this._selectDevice(item.id)}
            >
              ${item.label}
            </button>`,
        )}
      </div>
    </div>`;
  }

  private _renderDevicePicker() {
    const t = this.localize;
    if (isDefined("ha-selector")) {
      return html`<ha-selector
        .hass=${this.hass}
        .selector=${{ device: {} }}
        .value=${this._deviceId}
        .label=${t("connect.source_device")}
        .required=${true}
        @value-changed=${(ev: CustomEvent<{ value?: string }>) =>
          this._selectDevice(ev.detail.value || undefined)}
      ></ha-selector>`;
    }
    const devices = Object.values(this.hass.devices)
      .filter((device) => !isOwnDevice(device, this.entryId))
      .sort((a, b) => compareNames(displayDeviceName(a), displayDeviceName(b)));
    return html`<label class="field">
      <span class="label">${t("connect.source_device")} *</span>
      <select
        .value=${this._deviceId ?? ""}
        @change=${(ev: Event) =>
          this._selectDevice((ev.target as HTMLSelectElement).value || undefined)}
      >
        <option value="">—</option>
        ${devices.map(
          (device) =>
            html`<option value=${device.id}>${displayDeviceName(device)}</option>`,
        )}
      </select>
    </label>`;
  }

  /** Not-connected logical devices first, then the connected ones with their source. */
  private _roleOptions(): { value: string; label: string }[] {
    const t = this.localize;
    const named = this.roles
      .map((role) => ({ role, name: roleName(this.hass, role, t) }))
      .sort((a, b) => compareNames(a.name, b.name));
    const connected = (role: LogicalDeviceInfo) => boundProxies(role).length > 0;
    return [
      ...named
        .filter(({ role }) => !connected(role))
        .map(({ role, name }) => ({ value: role.id, label: name })),
      ...named
        .filter(({ role }) => connected(role))
        .map(({ role, name }) => ({
          value: role.id,
          label: t("connect.role_connected_to", {
            name,
            device:
              sourceDeviceIds(role)
                .map((id) => deviceName(this.hass, id, t("device.unknown")))
                .join(", ") || t("device.unknown"),
          }),
        })),
    ];
  }

  private _renderRolePicker() {
    const t = this.localize;
    const options = this._roleOptions();
    const pick = (value: string | undefined) => void this._selectRole(value);
    if (isDefined("ha-select")) {
      return html`<ha-select
        class="role-picker"
        .label=${t("connect.logical_device")}
        .options=${options}
        .value=${this._pickedRoleId}
        .required=${true}
        @selected=${(ev: CustomEvent<{ value: string }>) => {
          ev.stopPropagation();
          if (ev.detail.value !== undefined) {
            pick(String(ev.detail.value));
          }
        }}
      ></ha-select>`;
    }
    return html`<label class="field role-picker">
      <span class="label">${t("connect.logical_device")} *</span>
      <select
        .value=${this._pickedRoleId ?? ""}
        @change=${(ev: Event) =>
          pick((ev.target as HTMLSelectElement).value || undefined)}
      >
        <option value="">—</option>
        ${options.map(
          (option) =>
            html`<option
              value=${option.value}
              ?selected=${option.value === this._pickedRoleId}
              >${option.label}</option
            >`,
        )}
      </select>
    </label>`;
  }

  private _deviceInfo(role: LogicalDeviceInfo | undefined): string {
    const t = this.localize;
    const id = this._deviceId!;
    const users = rolesUsingDevice(this.roles, id).filter((r) => r.id !== role?.id);
    const usage = users.length
      ? t("connect.device_used_by", {
          names: users.map((r) => roleName(this.hass, r, t)).join(", "),
        })
      : t("connect.device_free");
    const online = deviceOnline(this.hass, id)
      ? t("source.available")
      : t("source.unavailable");
    return `${usage} · ${online}`;
  }

  private _renderMapping(role: LogicalDeviceInfo) {
    const t = this.localize;
    if (this._previewLoading) {
      return html`<div class="loading">${renderSpinner(32)}</div>`;
    }
    if (this._previewError) {
      return html`<div class="field-error">${this._previewError}</div>`;
    }
    if (!this._preview) {
      return nothing;
    }
    const device = deviceName(this.hass, this._deviceId, t("device.unknown"));
    return html`<div class="section-label">${t("connect.mapping")}</div>
      <div class="mapping">
        ${this._preview.map((row) => {
          const proxy = role.proxies.find((p) => p.id === row.proxy_id);
          if (!proxy) {
            return nothing;
          }
          const value = this._selection[row.proxy_id] ?? DISCONNECT;
          return html`<div class="mrow">
            <span class="micon"
              >${renderEntityIcon(
                proxy.entity_id ?? proxy.backing_entity_id,
                stateOf(this.hass, proxy.entity_id) ??
                  stateOf(this.hass, proxy.backing_entity_id),
              )}</span
            >
            <span class="mname nowrap">${proxyDisplayName(this.hass, role, proxy)}</span>
            <span class="arrow" aria-hidden="true">→</span>
            <span class="mselect">${this._renderSelect(row, proxy, value)}</span>
            ${!row.suggested
              ? html`<span class="mwarning warning-text"
                  >${t("connect.no_candidate", { device })}</span
                >`
              : nothing}
          </div>`;
        })}
      </div>`;
  }

  private _renderSelect(row: BindPreviewRow, proxy: ProxyInfo, value: string) {
    const t = this.localize;
    const keepAllowed =
      proxy.bound && proxy.backing_device_id !== this._deviceId;
    const options = [
      ...row.candidates.map((entityId) => ({
        value: entityId,
        label: entityShortName(this.hass, entityId, this._deviceId),
        secondary: entityId,
      })),
      { value: DISCONNECT, label: t("connect.option_disconnect") },
      ...(keepAllowed ? [{ value: KEEP, label: t("connect.option_keep") }] : []),
    ];
    const onChange = (next: string) => {
      this._selection = { ...this._selection, [row.proxy_id]: next };
      this._error = undefined;
    };
    if (isDefined("ha-select")) {
      return html`<ha-select
        .options=${options}
        .value=${value}
        .required=${true}
        aria-label=${proxyDisplayName(this.hass, this._role!, proxy)}
        @selected=${(ev: CustomEvent<{ value: string }>) => {
          ev.stopPropagation();
          if (ev.detail.value !== undefined) {
            onChange(String(ev.detail.value));
          }
        }}
      ></ha-select>`;
    }
    return html`<label class="field compact">
      <select
        .value=${value}
        @change=${(ev: Event) => onChange((ev.target as HTMLSelectElement).value)}
      >
        <optgroup label=${deviceName(this.hass, this._deviceId, "")}>
          ${row.candidates.map(
            (entityId) =>
              html`<option value=${entityId}>
                ${entityShortName(this.hass, entityId, this._deviceId)} (${entityId})
              </option>`,
          )}
        </optgroup>
        <optgroup label="—">
          <option value=${DISCONNECT}>${t("connect.option_disconnect")}</option>
          ${keepAllowed
            ? html`<option value=${KEEP}>${t("connect.option_keep")}</option>`
            : nothing}
        </optgroup>
      </select>
    </label>`;
  }

  private _resetPreview() {
    // An answer still on its way belongs to the former choice and is dropped.
    this._previewRequest++;
    this._previewLoading = false;
    this._preview = undefined;
    this._previewError = undefined;
    this._error = undefined;
    this._note = undefined;
    this._selection = {};
  }

  private async _selectDevice(deviceId: string | undefined) {
    this._deviceId = deviceId;
    this._resetPreview();
    if (
      !deviceId ||
      !this._role ||
      isOwnDevice(this.hass.devices[deviceId], this.entryId)
    ) {
      return;
    }
    await this._loadPreview(deviceId);
  }

  /** Choosing the logical device (opened from a source device) loads the mapping. */
  private async _selectRole(roleId: string | undefined) {
    this._pickedRoleId = roleId;
    const role = this._role;
    this._generation = role ? this._sumGeneration(role) : 0;
    this._resetPreview();
    if (
      !role ||
      !this._deviceId ||
      isOwnDevice(this.hass.devices[this._deviceId], this.entryId)
    ) {
      return;
    }
    await this._loadPreview(this._deviceId);
  }

  private async _loadPreview(deviceId: string) {
    const t = this.localize;
    const roleId = this._activeRoleId;
    if (!roleId) {
      return;
    }
    const request = ++this._previewRequest;
    this._previewLoading = true;
    try {
      const result = await previewBinding(this.hass, roleId, deviceId);
      if (request !== this._previewRequest) {
        return;
      }
      this._preview = result.mapping;
      const selection: Record<string, string> = {};
      for (const row of result.mapping) {
        selection[row.proxy_id] = row.suggested ?? DISCONNECT;
      }
      this._selection = selection;
    } catch (error) {
      if (request !== this._previewRequest) {
        return;
      }
      if (isWsError(error) && error.code === "not_found") {
        showToast(this, t("error.not_found"));
        fireInternal(this, "refetch");
        this._open = false;
        return;
      }
      this._previewError = t("connect.preview_failed");
    } finally {
      if (request === this._previewRequest) {
        this._previewLoading = false;
      }
    }
  }

  private async _submit(role: LogicalDeviceInfo) {
    const t = this.localize;
    if (!this._deviceId || !this._preview || this._submitting) {
      return;
    }
    const current = this._role;
    if (current && this._sumGeneration(current) !== this._generation) {
      // Someone changed the bindings while the dialog was open.
      this._generation = this._sumGeneration(current);
      this._note = t("connect.data_changed");
      await this._loadPreview(this._deviceId);
      return;
    }
    const bindings: Record<string, string | null> = {};
    for (const row of this._preview) {
      const value = this._selection[row.proxy_id] ?? DISCONNECT;
      if (value === KEEP) {
        continue;
      }
      bindings[row.proxy_id] = value === DISCONNECT ? null : value;
    }
    this._submitting = true;
    try {
      await bindDevice(this.hass, role.id, bindings);
      fireInternal(this, "bound", { roleId: role.id });
      this._open = false;
    } catch (error) {
      if (isWsError(error)) {
        if (
          error.code === "invalid_backing_entity" ||
          error.code === "invalid_running_total_backing"
        ) {
          this._error = t(`error.${error.code}`);
        } else if (error.code === "not_found") {
          showToast(this, t("error.not_found"));
          fireInternal(this, "refetch");
          this._open = false;
        } else {
          showToast(this, t("error.generic", { message: error.message }));
        }
      } else {
        showToast(this, t("error.generic", { message: String(error) }));
      }
    } finally {
      this._submitting = false;
    }
  }

  static styles = [
    ...fallbackStyles,
    css`
      .form {
        display: flex;
        flex-direction: column;
        gap: 16px;
        padding-top: 4px;
      }
      ha-selector {
        display: block;
        width: 100%;
      }
      .current {
        margin-bottom: -8px;
      }
      /* Under the logical-device picker, tucked against the field. */
      .current.under {
        margin: -10px 0 0;
        padding-left: 16px;
      }
      /* Under the title: the state of the fixed source device. */
      .device-info.top {
        margin: 0 0 -8px;
        padding-left: 0;
      }
      .suggestions {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }
      .device-info {
        margin-top: -10px;
        padding-left: 16px;
      }
      .section-label {
        font-weight: var(--ha-font-weight-medium, 500);
        margin-bottom: -8px;
      }
      .mapping {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .mrow {
        display: grid;
        grid-template-columns: 24px minmax(80px, 1fr) 16px minmax(0, 2fr);
        align-items: center;
        column-gap: 8px;
      }
      .micon {
        display: flex;
        color: var(--state-icon-color, var(--secondary-text-color));
        justify-content: center;
      }
      .arrow {
        color: var(--secondary-text-color);
        text-align: center;
      }
      .mwarning {
        grid-column: 4;
        font-size: var(--ha-font-size-s, 12px);
        padding-left: 16px;
      }
      ha-select {
        display: block;
        width: 100%;
      }
      .field.compact select {
        height: 48px;
      }
      .loading {
        display: flex;
        justify-content: center;
        padding: 16px 0;
      }
      .field-error {
        color: var(--error-color);
        font-size: var(--ha-font-size-s, 12px);
      }
      .note {
        color: var(--warning-color);
        font-size: var(--ha-font-size-s, 12px);
      }
      @media (max-width: 450px) {
        .mrow {
          grid-template-columns: 24px 1fr;
          row-gap: 4px;
        }
        .arrow {
          display: none;
        }
        .mselect,
        .mwarning {
          grid-column: 1 / -1;
        }
      }
    `,
  ];
}
