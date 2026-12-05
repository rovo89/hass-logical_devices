// Confirmation dialog: title, body, [Cancel] [Action]. Runs an async action
// with the primary button in its loading state and closes on success.
import { html, LitElement, css } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import { fireInternal, renderButton, showToast, defineElement } from "../elements";
import type { LocalizeFunc } from "../localize";
import { fallbackStyles } from "../styles";
import { isWsError, type HomeAssistant } from "../types";

export interface ConfirmParams {
  title: string;
  body: string;
  actionLabel: string;
  danger?: boolean;
  action: () => Promise<void>;
}

declare global {
  interface HTMLElementTagNameMap {
    "ld-confirm-dialog": LdConfirmDialog;
  }
}

@defineElement("ld-confirm-dialog")
export class LdConfirmDialog extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ attribute: false }) public localize!: LocalizeFunc;

  @property({ attribute: false }) public params!: ConfirmParams;

  @state() private _open = true;

  @state() private _busy = false;

  protected render() {
    const t = this.localize;
    return html`<ld-dialog
      .open=${this._open}
      .heading=${this.params.title}
      width="small"
      ?prevent-close=${this._busy}
      close-label=${t("common.close")}
      @closed=${() => fireInternal(this, "ld-dialog-closed")}
    >
      <p class="confirm-body">${this.params.body}</p>
      ${renderButton({
        slot: "secondaryAction",
        label: t("common.cancel"),
        appearance: "plain",
        disabled: this._busy,
        onClick: () => {
          this._open = false;
        },
      })}
      ${renderButton({
        slot: "primaryAction",
        label: this.params.actionLabel,
        appearance: "accent",
        variant: this.params.danger ? "danger" : "brand",
        loading: this._busy,
        class: "primary",
        onClick: this._confirm,
      })}
    </ld-dialog>`;
  }

  private _confirm = async () => {
    if (this._busy) {
      return;
    }
    this._busy = true;
    try {
      await this.params.action();
      fireInternal(this, "confirmed");
      this._open = false;
    } catch (error) {
      const t = this.localize;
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
      this._busy = false;
    }
  };

  static styles = [
    ...fallbackStyles,
    css`
      .confirm-body {
        margin: 0;
        white-space: pre-line;
      }
    `,
  ];
}
