// Dialog "Logisches Gerät erstellen": name, area, an optional template device
// whose entities become the proxies, running-total and connect-now switches,
// and the auto-naming checkbox. One dialog, no steps.
import { mdiSigma } from "@mdi/js";
import { css, html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import "../components/ld-dialog";
import { createDevice } from "../api";
import {
  fireInternal,
  isDefined,
  renderButton,
  renderCheckbox,
  renderSwitch,
  showToast,
  defineElement,
} from "../elements";
import { renderEntityIcon } from "../icons";
import type { LocalizeFunc } from "../localize";
import {
  compareNames,
  deviceName,
  displayDeviceName,
  formatValue,
  isOwnDevice,
  OTHER_CONTROL_DOMAINS,
  templateEntities,
  TOGGLE_DOMAINS,
  type TemplateEntity,
} from "../model";
import { fallbackStyles } from "../styles";
import { isWsError, type HomeAssistant, type ProxySpec } from "../types";

export type AutoNameKind = "main" | "power" | "energy" | "other";

export interface AutoNamePlan {
  deviceName: string;
  entities: { backing_entity_id: string; kind: AutoNameKind }[];
}

export interface CreatedDetail {
  logical_device_id: string;
  device_id: string | null;
  autoName: AutoNamePlan | null;
}

declare global {
  interface HTMLElementTagNameMap {
    "ld-create-dialog": LdCreateDialog;
  }
}

@defineElement("ld-create-dialog")
export class LdCreateDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  @property() public entryId?: string;

  @state() private _open = true;

  @state() private _name = "";

  @state() private _areaId?: string;

  @state() private _deviceId?: string;

  @state() private _checked = new Set<string>();

  @state() private _runningTotal = true;

  @state() private _connectNow = true;

  @state() private _autoName = true;

  @state() private _diagnosticsOpen = false;

  @state() private _submitting = false;

  @state() private _nameError?: string;

  @state() private _templateError?: string;

  protected willUpdate(changed: PropertyValues) {
    super.willUpdate(changed);
    if (changed.has("_deviceId")) {
      this._checked = new Set(
        this._entities()
          .filter((entity) => entity.preChecked)
          .map((entity) => entity.entry.entity_id),
      );
      this._templateError = undefined;
    }
  }

  private _entities(): TemplateEntity[] {
    return this._deviceId ? templateEntities(this.hass, this._deviceId) : [];
  }

  private _isOwnDevice(): boolean {
    return (
      !!this._deviceId &&
      isOwnDevice(this.hass.devices[this._deviceId], this.entryId)
    );
  }

  protected render() {
    const t = this.localize;
    const entities = this._entities();
    const main = entities.filter((entity) => !entity.diagnostic);
    const diagnostics = entities.filter((entity) => entity.diagnostic);
    const checked = entities.filter((entity) =>
      this._checked.has(entity.entry.entity_id),
    );
    const anyCumulative = checked.some((entity) => entity.cumulative);
    const ownDevice = this._isOwnDevice();
    const templateDevice = deviceName(this.hass, this._deviceId, "");

    return html`<ld-dialog
      .open=${this._open}
      .heading=${t("create.title")}
      ?prevent-close=${this._submitting}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <div class="form" @keydown=${this._keydown}>
        ${this._renderNameField()}
        ${this._renderAreaField()}
        <div class="divider"></div>
        <div class="section-label">${t("create.template_section")}</div>
        ${this._renderDeviceField()}
        ${ownDevice
          ? html`<div class="field-error">${t("connect.own_device")}</div>`
          : nothing}
        ${this._deviceId && !ownDevice
          ? html`
              ${entities.length
                ? html`<div class="pick-header">
                      <span>${t("create.pick_entities")}</span>
                      <span class="secondary"
                        >${t("create.selected_count", { count: checked.length })}</span
                      >
                    </div>
                    <div class="entities">
                      ${main.map((entity) => this._renderEntityRow(entity))}
                    </div>
                    ${diagnostics.length
                      ? this._renderDiagnostics(diagnostics)
                      : nothing}`
                : html`<div class="hint secondary">${t("create.no_supported_entities")}</div>`}
              ${this._templateError
                ? html`<div class="field-error">${this._templateError}</div>`
                : nothing}
            `
          : this._deviceId
            ? nothing
            : html`<div class="hint secondary">${t("create.no_entities_hint")}</div>`}
        ${checked.length
          ? html`<div class="divider"></div>
              ${anyCumulative
                ? html`<div class="switch-row">
                    ${renderSwitch({
                      checked: this._runningTotal,
                      label: t("create.running_total"),
                      onChange: (value) => {
                        this._runningTotal = value;
                      },
                    })}
                    <div class="switch-text">
                      <div>${t("create.running_total")}</div>
                      <div class="secondary">${t("create.running_total_help")}</div>
                    </div>
                  </div>`
                : nothing}
              <div class="switch-row">
                ${renderSwitch({
                  checked: this._connectNow,
                  label: t("create.connect_now", { device: templateDevice }),
                  onChange: (value) => {
                    this._connectNow = value;
                  },
                })}
                <div class="switch-text">
                  ${t("create.connect_now", { device: templateDevice })}
                </div>
              </div>
              <div class="switch-row">
                ${renderCheckbox({
                  checked: this._autoName,
                  label: t("create.auto_name"),
                  onChange: (value) => {
                    this._autoName = value;
                  },
                })}
                <div class="switch-text">
                  <div>${t("create.auto_name")}</div>
                  <div class="secondary">${t("create.auto_name_help")}</div>
                </div>
              </div>`
          : nothing}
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
        label: t("common.create"),
        appearance: "accent",
        loading: this._submitting,
        disabled: ownDevice,
        class: "primary",
        onClick: () => this._submit(),
      })}
    </ld-dialog>`;
  }

  private _renderNameField() {
    const t = this.localize;
    if (isDefined("ha-input")) {
      return html`<ha-input
        class="name"
        .label=${t("create.name")}
        .value=${this._name}
        required
        autofocus
        .hint=${this._nameError ?? ""}
        @input=${this._nameInput}
      ></ha-input>
      ${this._nameError && false ? nothing : nothing}`;
    }
    return html`<label class="field">
      <span class="label">${t("create.name")} *</span>
      <input
        type="text"
        .value=${this._name}
        required
        autofocus
        @input=${this._nameInput}
      />
      ${this._nameError
        ? html`<span class="helper error">${this._nameError}</span>`
        : nothing}
    </label>`;
  }

  private _nameInput = (ev: Event) => {
    this._name = (ev.target as HTMLInputElement).value;
    if (this._name.trim()) {
      this._nameError = undefined;
    }
  };

  private _renderAreaField() {
    const t = this.localize;
    if (isDefined("ha-selector")) {
      return html`<ha-selector
        .hass=${this.hass}
        .selector=${{ area: {} }}
        .value=${this._areaId}
        .label=${t("create.area")}
        .required=${false}
        @value-changed=${(ev: CustomEvent<{ value?: string }>) => {
          this._areaId = ev.detail.value || undefined;
        }}
      ></ha-selector>`;
    }
    const areas = Object.values(this.hass.areas).sort((a, b) =>
      compareNames(a.name, b.name),
    );
    return html`<label class="field">
      <span class="label">${t("create.area")}</span>
      <select
        .value=${this._areaId ?? ""}
        @change=${(ev: Event) => {
          this._areaId = (ev.target as HTMLSelectElement).value || undefined;
        }}
      >
        <option value="">—</option>
        ${areas.map(
          (area) => html`<option value=${area.area_id}>${area.name}</option>`,
        )}
      </select>
    </label>`;
  }

  private _renderDeviceField() {
    const t = this.localize;
    if (isDefined("ha-selector")) {
      return html`<ha-selector
        .hass=${this.hass}
        .selector=${{ device: {} }}
        .value=${this._deviceId}
        .label=${t("create.template_device")}
        .required=${false}
        @value-changed=${(ev: CustomEvent<{ value?: string }>) => {
          this._deviceId = ev.detail.value || undefined;
        }}
      ></ha-selector>`;
    }
    const devices = Object.values(this.hass.devices)
      .filter((device) => !isOwnDevice(device, this.entryId))
      .sort((a, b) => compareNames(displayDeviceName(a), displayDeviceName(b)));
    return html`<label class="field">
      <span class="label">${t("create.template_device")}</span>
      <select
        .value=${this._deviceId ?? ""}
        @change=${(ev: Event) => {
          this._deviceId = (ev.target as HTMLSelectElement).value || undefined;
        }}
      >
        <option value="">—</option>
        ${devices.map(
          (device) =>
            html`<option value=${device.id}>${displayDeviceName(device)}</option>`,
        )}
      </select>
    </label>`;
  }

  private _renderDiagnostics(diagnostics: TemplateEntity[]) {
    const t = this.localize;
    const header = t("create.diagnostic_group", { count: diagnostics.length });
    const rows = diagnostics.map((entity) => this._renderEntityRow(entity));
    if (isDefined("ha-expansion-panel")) {
      return html`<ha-expansion-panel
        .header=${header}
        .expanded=${this._diagnosticsOpen}
        @expanded-changed=${(ev: CustomEvent<{ expanded: boolean }>) => {
          this._diagnosticsOpen = ev.detail.expanded;
        }}
      >
        <div class="entities">${rows}</div>
      </ha-expansion-panel>`;
    }
    return html`<details
      class="diagnostics"
      ?open=${this._diagnosticsOpen}
      @toggle=${(ev: Event) => {
        this._diagnosticsOpen = (ev.target as HTMLDetailsElement).open;
      }}
    >
      <summary>${header}</summary>
      <div class="entities">${rows}</div>
    </details>`;
  }

  private _renderEntityRow(entity: TemplateEntity) {
    const t = this.localize;
    const id = entity.entry.entity_id;
    const checked = this._checked.has(id);
    const domainLabel =
      this.hass.localize(`component.${entity.domain}.title`) || entity.domain;
    return html`<div
      class="erow ${classMap({ checked })}"
      @click=${(ev: MouseEvent) => this._rowClick(ev, id)}
    >
      ${renderCheckbox({
        checked,
        label: entity.name,
        onChange: (value) => this._setChecked(id, value),
      })}
      <span class="eicon">${renderEntityIcon(id, entity.state)}</span>
      <span class="ename nowrap">${entity.name}</span>
      ${entity.cumulative && this._runningTotal && checked
        ? html`<span class="chip" title=${t("entity.running_total")}
            ><ha-svg-icon .path=${mdiSigma}></ha-svg-icon>Σ</span
          >`
        : nothing}
      <span class="estate nowrap">${formatValue(this.hass, id, t)}</span>
      <span class="edomain secondary nowrap">${domainLabel}</span>
    </div>`;
  }

  private _rowClick(ev: MouseEvent, id: string) {
    const fromCheckbox = ev
      .composedPath()
      .some(
        (node) =>
          node instanceof Element &&
          (node.localName === "ha-checkbox" || node.localName === "input"),
      );
    if (fromCheckbox) {
      return;
    }
    this._setChecked(id, !this._checked.has(id));
  }

  private _setChecked(id: string, value: boolean) {
    const next = new Set(this._checked);
    if (value) {
      next.add(id);
    } else {
      next.delete(id);
    }
    this._checked = next;
    this._templateError = undefined;
  }

  private _keydown = (ev: KeyboardEvent) => {
    if (
      ev.key === "Enter" &&
      (ev.target as HTMLElement).closest?.(".name, .field input") !== null &&
      !(ev.target as HTMLElement).matches?.("select, ha-selector, ha-selector *")
    ) {
      ev.preventDefault();
      this._submit();
    }
  };

  private async _submit() {
    if (this._submitting) {
      return;
    }
    const t = this.localize;
    const name = this._name.trim();
    if (!name) {
      this._nameError = t("create.name_required");
      this.renderRoot
        .querySelector<HTMLElement>(".name, .field input")
        ?.focus();
      return;
    }
    const entities = this._entities().filter((entity) =>
      this._checked.has(entity.entry.entity_id),
    );
    const proxies: ProxySpec[] = entities.map((entity) => ({
      backing_entity_id: entity.entry.entity_id,
      running_total: this._runningTotal && entity.cumulative,
      bound: this._connectNow,
    }));
    this._submitting = true;
    try {
      const result = await createDevice(this.hass, {
        name,
        area_id: this._areaId ?? null,
        proxies,
      });
      const detail: CreatedDetail = {
        logical_device_id: result.logical_device_id,
        device_id: result.device_id,
        autoName:
          this._autoName && entities.length
            ? this._autoNamePlan(name, entities)
            : null,
      };
      fireInternal(this, "created", detail);
      this._open = false;
    } catch (error) {
      if (isWsError(error)) {
        if (
          error.code === "invalid_backing_entity" ||
          error.code === "invalid_running_total_backing"
        ) {
          this._templateError = t(`error.${error.code}`);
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

  /** Which entity becomes the main one and which the power / energy sensor. */
  private _autoNamePlan(
    deviceNameValue: string,
    entities: TemplateEntity[],
  ): AutoNamePlan {
    const main =
      entities.find((entity) => TOGGLE_DOMAINS.includes(entity.domain)) ??
      entities.find((entity) => OTHER_CONTROL_DOMAINS.includes(entity.domain));
    const power = entities.find(
      (entity) =>
        entity.domain === "sensor" &&
        entity.state?.attributes.device_class === "power",
    );
    const energy = entities.find(
      (entity) =>
        entity.domain === "sensor" &&
        entity.state?.attributes.device_class === "energy",
    );
    return {
      deviceName: deviceNameValue,
      entities: entities.map((entity) => ({
        backing_entity_id: entity.entry.entity_id,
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
      ha-input,
      ha-selector {
        display: block;
        width: 100%;
      }
      .divider {
        height: 1px;
        background: var(--divider-color);
      }
      .section-label {
        font-weight: var(--ha-font-weight-medium, 500);
        margin-bottom: -8px;
      }
      .pick-header {
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        margin-bottom: -8px;
      }
      .entities {
        display: flex;
        flex-direction: column;
      }
      .erow {
        display: flex;
        align-items: center;
        gap: 8px;
        min-height: 48px;
        padding: 0 4px;
        border-radius: 8px;
        cursor: pointer;
      }
      .erow:hover {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.04);
      }
      .eicon {
        display: flex;
        color: var(--state-icon-color, var(--secondary-text-color));
        width: 24px;
        justify-content: center;
      }
      .ename {
        flex: 1 1 auto;
        min-width: 0;
      }
      .estate {
        flex: none;
        max-width: 30%;
        text-align: right;
      }
      .edomain {
        flex: none;
        width: 72px;
        text-align: right;
      }
      .chip ha-svg-icon {
        display: none;
      }
      .hint {
        margin-top: -4px;
      }
      .field-error {
        color: var(--error-color);
        font-size: var(--ha-font-size-s, 12px);
        margin-top: -8px;
      }
      .switch-row {
        display: flex;
        align-items: flex-start;
        gap: 16px;
      }
      .switch-row > ha-switch,
      .switch-row > ha-checkbox,
      .switch-row > .switch,
      .switch-row > .checkbox {
        flex: none;
        margin-top: 2px;
      }
      .switch-text {
        display: flex;
        flex-direction: column;
        gap: 2px;
        padding-top: 2px;
      }
      details.diagnostics summary {
        cursor: pointer;
        min-height: 40px;
        display: flex;
        align-items: center;
      }
      ha-expansion-panel {
        --expansion-panel-summary-padding: 0;
        --expansion-panel-content-padding: 0;
      }
    `,
  ];
}
