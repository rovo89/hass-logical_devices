// Dialog "Logisches Gerät bearbeiten": name and area of the logical device's
// device registry entry, saved through Home Assistant's own
// config/device_registry/update. The views render from hass.devices, so they
// follow without a refetch.
import { html, LitElement, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import { updateDeviceRegistryEntry } from "../api";
import {
  defineElement,
  fireInternal,
  renderButton,
  showToast,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import { fallbackStyles } from "../styles";
import { isWsError, type HomeAssistant } from "../types";
import {
  focusNameField,
  formStyles,
  isEnterInNameField,
  renderAreaField,
  renderNameField,
} from "./fields";

declare global {
  interface HTMLElementTagNameMap {
    "ld-edit-dialog": LdEditDialog;
  }
}

@defineElement("ld-edit-dialog")
export class LdEditDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  /** Device registry ID of the logical device. */
  @property() public deviceId!: string;

  @state() private _open = true;

  @state() private _name = "";

  @state() private _areaId?: string;

  @state() private _submitting = false;

  @state() private _nameError?: string;

  protected willUpdate(changed: PropertyValues) {
    super.willUpdate(changed);
    if (changed.has("deviceId")) {
      const device = this.hass.devices[this.deviceId];
      this._name = device?.name_by_user ?? device?.name ?? "";
      this._areaId = device?.area_id ?? undefined;
    }
  }

  protected render() {
    const t = this.localize;
    return html`<ld-dialog
      .open=${this._open}
      .heading=${t("edit.title")}
      width="small"
      ?prevent-close=${this._submitting}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <div class="form" @keydown=${this._keydown}>
        ${renderNameField({
          label: t("edit.name"),
          value: this._name,
          error: this._nameError,
          onInput: this._setName,
        })}
        ${renderAreaField(this.hass, {
          label: t("edit.area"),
          value: this._areaId,
          onChange: (value) => {
            this._areaId = value;
          },
        })}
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
        label: t("common.save"),
        appearance: "accent",
        loading: this._submitting,
        class: "primary",
        onClick: () => this._submit(),
      })}
    </ld-dialog>`;
  }

  private _setName = (value: string) => {
    this._name = value;
    if (value.trim()) {
      this._nameError = undefined;
    }
  };

  private _keydown = (ev: KeyboardEvent) => {
    if (isEnterInNameField(ev)) {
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
      this._nameError = t("edit.name_required");
      focusNameField(this.renderRoot);
      return;
    }
    const device = this.hass.devices[this.deviceId];
    const areaId = this._areaId ?? null;
    if (
      name === (device?.name_by_user ?? device?.name) &&
      areaId === (device?.area_id ?? null)
    ) {
      this._open = false;
      return;
    }
    this._submitting = true;
    try {
      await updateDeviceRegistryEntry(this.hass, this.deviceId, {
        name_by_user: name,
        area_id: areaId,
      });
      this._open = false;
    } catch (error) {
      if (isWsError(error) && error.code === "not_found") {
        showToast(this, t("error.not_found"));
        fireInternal(this, "refetch");
        this._open = false;
      } else {
        showToast(
          this,
          t("error.generic", {
            message: isWsError(error) ? error.message : String(error),
          }),
        );
      }
    } finally {
      this._submitting = false;
    }
  }

  static styles = [...fallbackStyles, formStyles];
}
