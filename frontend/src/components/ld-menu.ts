// Overflow menu: ha-dropdown with ha-dropdown-items when Home Assistant
// defines them, otherwise a plain role="menu" popup below the trigger.
import { mdiDotsVertical } from "@mdi/js";
import { css, html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import {
  fireInternal,
  isDefined,
  renderIconButton,
  renderSvgIcon,
  stopPropagation,
  defineElement,
} from "../elements";
import { fallbackStyles } from "../styles";

export interface MenuItem {
  id: string;
  label: string;
  iconPath?: string;
  danger?: boolean;
  disabled?: boolean;
  /** Renders a separator instead of an item. */
  divider?: boolean;
}

declare global {
  interface HTMLElementTagNameMap {
    "ld-menu": LdMenu;
  }
}

@defineElement("ld-menu")
export class LdMenu extends LitElement {
  @property({ attribute: false }) public items: MenuItem[] = [];

  @property() public label = "Menu";

  @property({ attribute: false }) public iconPath = mdiDotsVertical;

  @state() private _open = false;

  @state() private _position = { top: 0, left: 0, right: 0 };

  protected render() {
    if (isDefined("ha-dropdown") && isDefined("ha-dropdown-item")) {
      return html`<ha-dropdown
        placement="bottom-end"
        @wa-select=${this._dropdownSelect}
        @click=${stopPropagation}
      >
        ${renderIconButton({
          path: this.iconPath,
          label: this.label,
          slot: "trigger",
        })}
        ${this.items.map((item) =>
          item.divider
            ? isDefined("wa-divider")
              ? html`<wa-divider></wa-divider>`
              : html`<div class="divider" role="separator"></div>`
            : html`<ha-dropdown-item
                .value=${item.id}
                ?disabled=${item.disabled ?? false}
                variant=${item.danger ? "danger" : "default"}
              >
                ${item.iconPath
                  ? html`<ha-svg-icon
                      slot="icon"
                      .path=${item.iconPath}
                    ></ha-svg-icon>`
                  : nothing}
                ${item.label}
              </ha-dropdown-item>`,
        )}
      </ha-dropdown>`;
    }
    return html`
      ${renderIconButton({
        path: this.iconPath,
        label: this.label,
        class: "trigger",
        onClick: this._toggle,
      })}
      ${this._open
        ? html`<div
            class="menu"
            role="menu"
            style="top: ${this._position.top}px; right: ${this._position
              .right}px"
            @keydown=${this._menuKeydown}
            @click=${stopPropagation}
          >
            ${this.items.map((item) =>
              item.divider
                ? html`<div class="divider" role="separator"></div>`
                : html`<button
                    type="button"
                    role="menuitem"
                    class=${classMap({ danger: !!item.danger })}
                    ?disabled=${item.disabled ?? false}
                    @click=${() => this._pick(item.id)}
                  >
                    ${item.iconPath ? renderSvgIcon(item.iconPath) : nothing}
                    <span>${item.label}</span>
                  </button>`,
            )}
          </div>`
        : nothing}
    `;
  }

  private _dropdownSelect = (ev: CustomEvent<{ item: { value: string } }>) => {
    ev.stopPropagation();
    this._emit(ev.detail.item.value);
  };

  private _emit(id: string) {
    fireInternal(this, "menu-action", { id });
  }

  private _toggle = (ev: Event) => {
    ev.stopPropagation();
    ev.preventDefault();
    if (this._open) {
      this._close();
      return;
    }
    const rect = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    this._position = {
      top: rect.bottom + 4,
      left: rect.left,
      right: Math.max(8, window.innerWidth - rect.right),
    };
    this._open = true;
  };

  private _pick(id: string) {
    this._close();
    this._emit(id);
  }

  private _close() {
    this._open = false;
    this.renderRoot.querySelector<HTMLElement>(".trigger")?.focus();
  }

  protected updated(changed: PropertyValues) {
    super.updated(changed);
    if (changed.has("_open")) {
      if (this._open) {
        document.addEventListener("click", this._outsideClick, true);
        document.addEventListener("keydown", this._documentKeydown, true);
        requestAnimationFrame(() => {
          this.renderRoot
            .querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')
            ?.focus();
        });
      } else {
        this._removeListeners();
      }
    }
  }

  public disconnectedCallback() {
    super.disconnectedCallback();
    this._removeListeners();
  }

  private _removeListeners() {
    document.removeEventListener("click", this._outsideClick, true);
    document.removeEventListener("keydown", this._documentKeydown, true);
  }

  private _outsideClick = (ev: Event) => {
    if (!ev.composedPath().includes(this)) {
      this._open = false;
    }
  };

  private _documentKeydown = (ev: KeyboardEvent) => {
    if (ev.key === "Escape") {
      ev.stopPropagation();
      this._close();
    }
  };

  private _menuKeydown = (ev: KeyboardEvent) => {
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") {
      return;
    }
    ev.preventDefault();
    const items = [
      ...this.renderRoot.querySelectorAll<HTMLElement>(
        '[role="menuitem"]:not([disabled])',
      ),
    ];
    const active = this.shadowRoot?.activeElement;
    const index = active instanceof HTMLElement ? items.indexOf(active) : -1;
    const next =
      ev.key === "ArrowDown"
        ? items[(index + 1) % items.length]
        : items[(index - 1 + items.length) % items.length];
    next?.focus();
  };

  static styles = [
    ...fallbackStyles,
    css`
      :host {
        display: inline-block;
        position: relative;
      }
      ha-dropdown {
        display: inline-block;
      }
      .menu {
        position: fixed;
        z-index: 200;
        min-width: 200px;
        padding: 8px 0;
        background: var(--card-background-color);
        color: var(--primary-text-color);
        border-radius: var(--ha-card-border-radius, 12px);
        border: 1px solid var(--divider-color);
        box-shadow:
          0 5px 5px -3px rgba(0, 0, 0, 0.2),
          0 8px 10px 1px rgba(0, 0, 0, 0.14),
          0 3px 14px 2px rgba(0, 0, 0, 0.12);
      }
      .menu button {
        display: flex;
        align-items: center;
        gap: 16px;
        width: 100%;
        height: 48px;
        padding: 0 16px;
        border: none;
        background: transparent;
        color: inherit;
        font: inherit;
        text-align: left;
        cursor: pointer;
        white-space: nowrap;
      }
      .menu button:hover:not(:disabled),
      .menu button:focus-visible {
        background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.08);
        outline: none;
      }
      .menu button:disabled {
        color: var(--disabled-text-color);
        cursor: default;
      }
      .menu button.danger {
        color: var(--error-color);
      }
      .divider {
        height: 1px;
        margin: 8px 0;
        background: var(--divider-color);
      }
    `,
  ];
}
