// Dialog shell: Home Assistant's ha-dialog (wa-dialog based, renders in the
// browser's top layer) when defined, otherwise a native <dialog> opened with
// showModal(), both styled from HA's dialog tokens.
//
// Slots: default = body, "secondaryAction" and "primaryAction" = footer buttons.
// Fires "closed" once the dialog has closed (scrim, Escape, close button or
// `open = false`).
import { mdiClose } from "@mdi/js";
import { css, html, LitElement, type PropertyValues } from "lit";
import { property, query } from "lit/decorators.js";
import { fireInternal, isDefined, renderIconButton, defineElement } from "../elements";
import { fallbackStyles } from "../styles";

declare global {
  interface HTMLElementTagNameMap {
    "ld-dialog": LdDialog;
  }
}

@defineElement("ld-dialog")
export class LdDialog extends LitElement {
  @property() public heading = "";

  @property({ type: Boolean }) public open = false;

  @property() public width: "small" | "medium" | "large" = "medium";

  /** Keep the dialog open on scrim click and Escape, e.g. while saving. */
  @property({ type: Boolean, attribute: "prevent-close" })
  public preventClose = false;

  @property({ attribute: "close-label" }) public closeLabel = "Close";

  @query("dialog") private _nativeDialog?: HTMLDialogElement;

  private _useHaDialog = isDefined("ha-dialog");

  protected render() {
    if (this._useHaDialog) {
      const footer = isDefined("ha-dialog-footer")
        ? html`<ha-dialog-footer slot="footer">
            <slot name="secondaryAction" slot="secondaryAction"></slot>
            <slot name="primaryAction" slot="primaryAction"></slot>
          </ha-dialog-footer>`
        : html`<div slot="footer" class="footer">
            <slot name="secondaryAction"></slot>
            <slot name="primaryAction"></slot>
          </div>`;
      return html`<ha-dialog
        .open=${this.open}
        header-title=${this.heading}
        width=${this.width}
        ?prevent-scrim-close=${this.preventClose}
        @closed=${this._haClosed}
      >
        <div class="body"><slot></slot></div>
        ${footer}
      </ha-dialog>`;
    }
    return html`<dialog
      class=${this.width}
      aria-labelledby="title"
      @close=${this._nativeClosed}
      @cancel=${this._nativeCancel}
      @click=${this._scrimClick}
    >
      <div class="surface" @click=${(ev: Event) => ev.stopPropagation()}>
        <header>
          ${renderIconButton({
            path: mdiClose,
            label: this.closeLabel,
            onClick: () => this._requestClose(),
          })}
          <h2 id="title">${this.heading}</h2>
        </header>
        <div class="body"><slot></slot></div>
        <footer>
          <slot name="secondaryAction"></slot>
          <slot name="primaryAction"></slot>
        </footer>
      </div>
    </dialog>`;
  }

  protected updated(changed: PropertyValues) {
    super.updated(changed);
    if (this._useHaDialog || !changed.has("open")) {
      return;
    }
    const dialog = this._nativeDialog;
    if (!dialog) {
      return;
    }
    if (this.open && !dialog.open) {
      dialog.showModal();
      requestAnimationFrame(() => {
        this.querySelector<HTMLElement>("[autofocus]")?.focus();
      });
    } else if (!this.open && dialog.open) {
      dialog.close();
    }
  }

  private _haClosed = (ev: Event) => {
    ev.stopPropagation();
    this.open = false;
    fireInternal(this, "closed");
  };

  private _nativeClosed = () => {
    this.open = false;
    fireInternal(this, "closed");
  };

  private _nativeCancel = (ev: Event) => {
    if (this.preventClose) {
      ev.preventDefault();
    }
  };

  private _scrimClick = () => {
    this._requestClose();
  };

  private _requestClose() {
    if (!this.preventClose) {
      this.open = false;
    }
  }

  static styles = [
    ...fallbackStyles,
    css`
      :host {
        display: contents;
      }
      ha-dialog {
        --ha-dialog-width-md: 560px;
        --ha-dialog-width-sm: 420px;
        --dialog-content-padding: 24px;
        /* Titles carry device names: let them wrap instead of clipping. */
        --ha-dialog-header-white-space: normal;
        --ha-dialog-header-title-height: auto;
      }
      .body {
        color: var(--primary-text-color);
      }
      .footer {
        display: flex;
        justify-content: flex-end;
        gap: 12px;
        width: 100%;
      }
      dialog {
        padding: 0;
        border: none;
        background: transparent;
        max-width: 100vw;
        max-height: 100vh;
        color: var(--primary-text-color);
      }
      dialog::backdrop {
        background: rgba(0, 0, 0, 0.32);
      }
      .surface {
        display: flex;
        flex-direction: column;
        width: min(560px, calc(100vw - 32px));
        max-height: calc(100vh - 32px);
        background: var(--mdc-theme-surface, var(--card-background-color));
        border-radius: var(--ha-dialog-border-radius, 28px);
        box-shadow:
          0 11px 15px -7px rgba(0, 0, 0, 0.2),
          0 24px 38px 3px rgba(0, 0, 0, 0.14),
          0 9px 46px 8px rgba(0, 0, 0, 0.12);
        overflow: hidden;
      }
      dialog.small .surface {
        width: min(420px, calc(100vw - 32px));
      }
      header {
        display: flex;
        align-items: center;
        gap: 4px;
        padding: 8px 8px 0;
        min-height: 56px;
      }
      header h2 {
        margin: 0;
        font-size: var(--ha-font-size-xl, 20px);
        font-weight: var(--ha-font-weight-medium, 500);
        line-height: 1.2;
        overflow-wrap: anywhere;
      }
      dialog .body {
        padding: 8px 24px 24px;
        overflow: auto;
        flex: 1 1 auto;
      }
      footer {
        display: flex;
        justify-content: flex-end;
        gap: 12px;
        padding: 0 24px 24px;
      }
      @media (max-width: 450px), (max-height: 500px) {
        .surface,
        dialog.small .surface {
          width: 100vw;
          height: 100vh;
          max-height: 100vh;
          border-radius: 0;
        }
      }
    `,
  ];
}
