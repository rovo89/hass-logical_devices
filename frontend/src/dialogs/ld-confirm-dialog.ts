// Confirmation dialog: title, body, [Cancel] [Action]. Runs an async action
// with the primary button in its loading state and closes on success. An
// action that works in steps reports them through the callback it is given;
// the button then shows that text next to a spinner.
import { html, LitElement, css } from "lit";
import { property, state } from "lit/decorators.js";
import "../components/ld-dialog";
import {
  fireInternal,
  renderButton,
  renderSpinner,
  showToast,
  defineElement,
} from "../elements";
import type { LocalizeFunc } from "../localize";
import { fallbackStyles } from "../styles";
import { isWsError, type HomeAssistant } from "../types";

export interface ConfirmParams {
  title: string;
  body: string;
  actionLabel: string;
  danger?: boolean;
  /** `progress` replaces the button label while the action runs. */
  action: (progress: (text: string) => void) => Promise<void>;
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

  @state() private _progress?: string;

  protected render() {
    const t = this.localize;
    const progress = this._busy ? this._progress : undefined;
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
        // The loading state of ha-button hides the label: with a progress
        // text the button shows its own spinner instead.
        label:
          progress === undefined
            ? this.params.actionLabel
            : html`<span class="progress">${renderSpinner(16)}${progress}</span>`,
        appearance: "accent",
        variant: this.params.danger ? "danger" : "brand",
        loading: this._busy && progress === undefined,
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
    let closing = false;
    try {
      await this.params.action((text) => {
        this._progress = text;
      });
      fireInternal(this, "confirmed");
      closing = true;
      this._open = false;
    } catch (error) {
      const t = this.localize;
      if (isWsError(error) && error.code === "not_found") {
        showToast(this, t("error.not_found"));
        fireInternal(this, "refetch");
        closing = true;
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
      // A closing dialog keeps its busy look until it is gone.
      if (!closing) {
        this._busy = false;
        this._progress = undefined;
      }
    }
  };

  static styles = [
    ...fallbackStyles,
    css`
      .confirm-body {
        margin: 0;
        white-space: pre-line;
      }
      .progress {
        display: inline-flex;
        align-items: center;
        gap: 8px;
      }
      /* The spinner sits on the accent colour of the button. */
      .progress .spinner {
        color: inherit;
        --ha-spinner-indicator-color: currentColor;
        --ha-spinner-divider-color: rgba(255, 255, 255, 0.35);
      }
      .progress .spinner.ring {
        border-color: rgba(255, 255, 255, 0.35);
        border-top-color: currentColor;
      }
    `,
  ];
}
