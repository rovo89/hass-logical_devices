// Dialog "Entität hinzufügen": one more entity for a logical device, picked
// from the supported platforms. Switches below the picker: keep a running
// total (counters only), connect right away, name power and energy sensors
// sensibly.
import { html, LitElement, nothing } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import { createProxy } from "../api";
import { defineElement, fireInternal, renderButton } from "../elements";
import type { LocalizeFunc } from "../localize";
import {
  domainOf,
  isCumulative,
  proxyEntityIds,
  roleName,
} from "../model";
import { autoNamePlan, type AutoNamePlan } from "../naming";
import { fallbackStyles } from "../styles";
import {
  SUPPORTED_PLATFORMS,
  type HomeAssistant,
  type LogicalDeviceInfo,
} from "../types";
import { handleCommandError } from "./errors";
import { formStyles, renderEntityField, renderSwitchRow } from "./fields";

export interface AddedDetail {
  roleId: string;
  /** Set when there is a name to give once the new entity exists. */
  autoName: AutoNamePlan | null;
}

declare global {
  interface HTMLElementTagNameMap {
    "ld-add-entity-dialog": LdAddEntityDialog;
  }
}

@defineElement("ld-add-entity-dialog")
export class LdAddEntityDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  @property() public roleId!: string;

  /** The live list, so the dialog sees changes made underneath it. */
  @property({ attribute: false }) public roles: LogicalDeviceInfo[] = [];

  @state() private _open = true;

  @state() private _entityId?: string;

  @state() private _runningTotal = true;

  @state() private _connectNow = true;

  @state() private _autoName = true;

  @state() private _submitting = false;

  @state() private _error?: string;

  private get _role(): LogicalDeviceInfo | undefined {
    return this.roles.find((role) => role.id === this.roleId);
  }

  protected render() {
    const role = this._role;
    if (!role) {
      return nothing;
    }
    const t = this.localize;
    const cumulative =
      !!this._entityId &&
      domainOf(this._entityId) === "sensor" &&
      isCumulative(this.hass.states[this._entityId]);
    return html`<ld-dialog
      .open=${this._open}
      .heading=${t("add_entity.title")}
      ?prevent-close=${this._submitting}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <div class="form">
        ${renderEntityField(this.hass, {
          label: t("add_entity.source"),
          value: this._entityId,
          domains: SUPPORTED_PLATFORMS,
          exclude: proxyEntityIds(this.hass, this.roles),
          onChange: (value) => {
            this._entityId = value;
            this._error = undefined;
          },
        })}
        ${this._error
          ? html`<div class="field-error">${this._error}</div>`
          : nothing}
        ${this._entityId
          ? html`<div class="divider"></div>
              ${cumulative
                ? renderSwitchRow({
                    checked: this._runningTotal,
                    label: t("add_entity.running_total"),
                    help: t("create.running_total_help"),
                    onChange: (value) => {
                      this._runningTotal = value;
                    },
                  })
                : nothing}
              ${renderSwitchRow({
                checked: this._connectNow,
                label: t("add_entity.connect_now"),
                onChange: (value) => {
                  this._connectNow = value;
                },
              })}
              ${renderSwitchRow({
                checked: this._autoName,
                label: t("add_entity.auto_name"),
                help: t("add_entity.auto_name_help"),
                onChange: (value) => {
                  this._autoName = value;
                },
              })}`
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
        label: t("common.add"),
        appearance: "accent",
        loading: this._submitting,
        disabled: !this._entityId,
        class: "primary",
        onClick: () => this._submit(),
      })}
    </ld-dialog>`;
  }

  private async _submit() {
    const role = this._role;
    const entityId = this._entityId;
    if (!role || !entityId || this._submitting) {
      return;
    }
    const state = this.hass.states[entityId];
    const cumulative = domainOf(entityId) === "sensor" && isCumulative(state);
    this._submitting = true;
    try {
      const { proxy_id } = await createProxy(this.hass, {
        logical_device_id: role.id,
        backing_entity_id: entityId,
        running_total: this._runningTotal && cumulative,
        bound: this._connectNow,
      });
      // Only power and energy sensors get a name; the main entity of the
      // device keeps its own.
      const plan = autoNamePlan(
        roleName(this.hass, role, this.localize),
        [
          {
            entityId,
            domain: domainOf(entityId),
            deviceClass: state?.attributes.device_class,
          },
        ],
        { main: false },
      );
      const entry = plan.entities[0]!;
      const detail: AddedDetail = {
        roleId: role.id,
        autoName:
          this._autoName && entry.kind !== "other"
            ? { ...plan, entities: [{ ...entry, proxy_id }] }
            : null,
      };
      fireInternal(this, "added", detail);
      this._open = false;
    } catch (error) {
      const failure = handleCommandError(this, this.localize, error);
      this._error = failure.inline;
      if (failure.close) {
        this._open = false;
      }
    } finally {
      this._submitting = false;
    }
  }

  static styles = [...fallbackStyles, formStyles];
}
