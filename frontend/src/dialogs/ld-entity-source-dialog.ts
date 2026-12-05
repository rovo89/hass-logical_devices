// Dialog "Quelle ändern" / "Verbinden" for one entity of a logical device: an
// entity picker for the proxy's platform. Submitting rebinds the proxy.
import { html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import { rebindProxy } from "../api";
import {
  defineElement,
  fireInternal,
  renderButton,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import { cumulativeSensorIds, proxyEntityIds } from "../model";
import { fallbackStyles } from "../styles";
import type { HomeAssistant, LogicalDeviceInfo, ProxyInfo } from "../types";
import { proxyDisplayName } from "../views/ld-device-details";
import { handleCommandError } from "./errors";
import { formStyles, renderEntityField } from "./fields";

declare global {
  interface HTMLElementTagNameMap {
    "ld-entity-source-dialog": LdEntitySourceDialog;
  }
}

@defineElement("ld-entity-source-dialog")
export class LdEntitySourceDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  @property() public roleId!: string;

  @property() public proxyId!: string;

  /** The live list, so the dialog sees changes made underneath it. */
  @property({ attribute: false }) public roles: LogicalDeviceInfo[] = [];

  @state() private _open = true;

  @state() private _entityId?: string;

  @state() private _submitting = false;

  @state() private _error?: string;

  private _prefilled = false;

  private get _role(): LogicalDeviceInfo | undefined {
    return this.roles.find((role) => role.id === this.roleId);
  }

  private get _proxy(): ProxyInfo | undefined {
    return this._role?.proxies.find((proxy) => proxy.id === this.proxyId);
  }

  protected willUpdate(changed: PropertyValues) {
    super.willUpdate(changed);
    const proxy = this._proxy;
    if (!proxy) {
      if (changed.has("roles") && this._open) {
        // The entity vanished underneath the dialog.
        this._open = false;
      }
      return;
    }
    if (!this._prefilled) {
      // The last source, as long as it still exists.
      this._prefilled = true;
      const last = proxy.resolved_backing_entity_id ?? proxy.backing_entity_id;
      if (this.hass.states[last] || this.hass.entities[last]) {
        this._entityId = last;
      }
    }
  }

  protected render() {
    const role = this._role;
    const proxy = this._proxy;
    if (!role || !proxy) {
      return nothing;
    }
    const t = this.localize;
    const name = proxyDisplayName(this.hass, role, proxy);
    const unchanged =
      proxy.bound && this._entityId === proxy.resolved_backing_entity_id;
    return html`<ld-dialog
      .open=${this._open}
      .heading=${proxy.bound
        ? t("change_source.title", { name })
        : t("connect_entity.title", { name })}
      width="small"
      ?prevent-close=${this._submitting}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <div class="form">
        ${renderEntityField(this.hass, {
          label: t("add_entity.source"),
          value: this._entityId,
          domains: [proxy.platform],
          exclude: proxyEntityIds(this.hass, this.roles),
          // A running total needs a counter; the backend validates the unit.
          include: proxy.running_total
            ? cumulativeSensorIds(this.hass)
            : undefined,
          onChange: (value) => {
            this._entityId = value;
            this._error = undefined;
          },
        })}
        ${this._error
          ? html`<div class="field-error">${this._error}</div>`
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
        label: proxy.bound ? t("common.change") : t("action.connect"),
        appearance: "accent",
        loading: this._submitting,
        disabled: !this._entityId || unchanged,
        class: "primary",
        onClick: () => this._submit(),
      })}
    </ld-dialog>`;
  }

  private async _submit() {
    const role = this._role;
    const proxy = this._proxy;
    if (!role || !proxy || !this._entityId || this._submitting) {
      return;
    }
    this._submitting = true;
    try {
      await rebindProxy(this.hass, proxy.id, this._entityId);
      fireInternal(this, "bound", { roleId: role.id });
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
