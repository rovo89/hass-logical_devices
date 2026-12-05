// Element availability and the small shared render helpers with their
// plain-HTML fallbacks. Home Assistant elements are used when the page has
// defined them; the fallbacks are styled from HA's CSS variables.
import { html, nothing, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { mdiLoading } from "@mdi/js";

/** Set `localStorage["ld-force-fallback"] = "1"` to test the fallbacks. */
const forceFallback = (): boolean => {
  try {
    return localStorage.getItem("ld-force-fallback") === "1";
  } catch {
    return false;
  }
};

export const isDefined = (tag: string): boolean =>
  !forceFallback() && customElements.get(tag) !== undefined;

/**
 * Class decorator like Lit's customElement, but tolerant of the module being
 * imported twice: Home Assistant re-imports the panel module whenever the
 * registered module URL changes (a new cache-buster after a config-entry
 * reload during development), and a second define would throw.
 */
export const defineElement =
  (tag: string) =>
  (cls: CustomElementConstructor): void => {
    if (!customElements.get(tag)) {
      customElements.define(tag, cls);
    }
  };

export const fireEvent = <T>(
  target: EventTarget,
  type: string,
  detail?: T,
  options: { bubbles?: boolean; composed?: boolean } = {},
) => {
  const event = new CustomEvent(type, {
    detail,
    bubbles: options.bubbles ?? true,
    composed: options.composed ?? true,
  });
  target.dispatchEvent(event);
  return event;
};

/** An event for the panel's own elements: neither bubbles nor leaves the shadow root. */
export const fireInternal = <T>(target: EventTarget, type: string, detail?: T) =>
  fireEvent(target, type, detail, { bubbles: false, composed: false });

export const showToast = (target: EventTarget, message: string) =>
  fireEvent(target, "hass-notification", { message });

export const showMoreInfo = (target: EventTarget, entityId: string) =>
  fireEvent(target, "hass-more-info", { entityId });

/** Navigate within Home Assistant's single-page app. */
export const navigate = (path: string, replace = false) => {
  if (replace) {
    history.replaceState(null, "", path);
  } else {
    history.pushState(null, "", path);
  }
  fireEvent(window, "location-changed", { replace });
};

export const renderSvgIcon = (
  path: string,
  options: { class?: string; size?: number; title?: string } = {},
): TemplateResult =>
  isDefined("ha-svg-icon")
    ? html`<ha-svg-icon
        class=${ifDefined(options.class)}
        .path=${path}
        title=${ifDefined(options.title)}
        style=${options.size ? `--mdc-icon-size: ${options.size}px` : ""}
      ></ha-svg-icon>`
    : html`<svg
        class="svg-icon ${options.class ?? ""}"
        viewBox="0 0 24 24"
        style=${options.size
          ? `width: ${options.size}px; height: ${options.size}px`
          : ""}
        aria-hidden="true"
      >
        ${options.title ? html`<title>${options.title}</title>` : nothing}
        <path d=${path}></path>
      </svg>`;

export interface ButtonOptions {
  label: string | TemplateResult;
  onClick?: (ev: Event) => void;
  appearance?: "accent" | "filled" | "outlined" | "plain";
  variant?: "brand" | "neutral" | "danger";
  size?: "s" | "m" | "l";
  disabled?: boolean;
  loading?: boolean;
  iconPath?: string;
  class?: string;
  slot?: string;
  title?: string;
  type?: "button" | "submit";
  autofocus?: boolean;
}

export const renderButton = (options: ButtonOptions): TemplateResult => {
  const appearance = options.appearance ?? "plain";
  const variant = options.variant ?? "brand";
  if (isDefined("ha-button")) {
    return html`<ha-button
      class=${ifDefined(options.class)}
      slot=${ifDefined(options.slot)}
      appearance=${appearance}
      variant=${variant}
      size=${ifDefined(options.size)}
      .disabled=${options.disabled ?? false}
      .loading=${options.loading ?? false}
      title=${ifDefined(options.title)}
      ?autofocus=${options.autofocus ?? false}
      @click=${options.onClick}
    >
      ${options.iconPath
        ? html`<span slot="start">${renderSvgIcon(options.iconPath)}</span>`
        : nothing}
      ${options.label}
    </ha-button>`;
  }
  const classes = [
    "btn",
    appearance,
    variant,
    `size-${options.size ?? "m"}`,
    options.loading ? "loading" : "",
    options.class ?? "",
  ]
    .filter(Boolean)
    .join(" ");
  return html`<button
    type=${options.type ?? "button"}
    class=${classes}
    slot=${ifDefined(options.slot)}
    ?disabled=${(options.disabled ?? false) || (options.loading ?? false)}
    title=${ifDefined(options.title)}
    ?autofocus=${options.autofocus ?? false}
    @click=${options.onClick}
  >
    ${options.loading
      ? html`<span class="btn-spinner">${renderSvgIcon(mdiLoading)}</span>`
      : options.iconPath
        ? renderSvgIcon(options.iconPath)
        : nothing}
    <span class="btn-label">${options.label}</span>
  </button>`;
};

export interface IconButtonOptions {
  path: string;
  label: string;
  onClick?: (ev: Event) => void;
  disabled?: boolean;
  slot?: string;
  class?: string;
  href?: string;
}

export const renderIconButton = (options: IconButtonOptions): TemplateResult =>
  isDefined("ha-icon-button")
    ? html`<ha-icon-button
        class=${ifDefined(options.class)}
        slot=${ifDefined(options.slot)}
        .path=${options.path}
        .label=${options.label}
        .disabled=${options.disabled ?? false}
        @click=${options.onClick}
      ></ha-icon-button>`
    : html`<button
        type="button"
        class="icon-btn ${options.class ?? ""}"
        slot=${ifDefined(options.slot)}
        aria-label=${options.label}
        title=${options.label}
        ?disabled=${options.disabled ?? false}
        @click=${options.onClick}
      >
        ${renderSvgIcon(options.path)}
      </button>`;

export interface SwitchOptions {
  checked: boolean;
  disabled?: boolean;
  label: string;
  onChange?: (checked: boolean) => void;
  /** Visible label text next to the switch. */
  text?: string | TemplateResult;
  class?: string;
}

export const renderSwitch = (options: SwitchOptions): TemplateResult => {
  const onChange = (ev: Event) => {
    ev.stopPropagation();
    const target = ev.target as HTMLInputElement;
    options.onChange?.(target.checked);
  };
  if (isDefined("ha-switch")) {
    return html`<ha-switch
      class=${ifDefined(options.class)}
      .checked=${options.checked}
      .disabled=${options.disabled ?? false}
      aria-label=${options.label}
      title=${options.label}
      @change=${onChange}
      @click=${(ev: Event) => ev.stopPropagation()}
      >${options.text ?? nothing}</ha-switch
    >`;
  }
  const classes = ["switch", options.class ?? "", options.disabled ? "disabled" : ""]
    .filter(Boolean)
    .join(" ");
  return html`<label
    class=${classes}
    title=${options.label}
    @click=${(ev: Event) => ev.stopPropagation()}
  >
    <input
      type="checkbox"
      role="switch"
      .checked=${options.checked}
      ?disabled=${options.disabled ?? false}
      aria-label=${options.label}
      @change=${onChange}
    />
    <span class="track"><span class="thumb"></span></span>
    ${options.text ? html`<span class="switch-text">${options.text}</span>` : nothing}
  </label>`;
};

export interface CheckboxOptions {
  checked: boolean;
  disabled?: boolean;
  label: string;
  onChange: (checked: boolean) => void;
  text?: string | TemplateResult;
}

export const renderCheckbox = (options: CheckboxOptions): TemplateResult => {
  const onChange = (ev: Event) => {
    ev.stopPropagation();
    options.onChange((ev.target as HTMLInputElement).checked);
  };
  if (isDefined("ha-checkbox")) {
    return html`<ha-checkbox
      .checked=${options.checked}
      .disabled=${options.disabled ?? false}
      aria-label=${options.label}
      @change=${onChange}
      >${options.text ?? nothing}</ha-checkbox
    >`;
  }
  return html`<label class="checkbox">
    <input
      type="checkbox"
      .checked=${options.checked}
      ?disabled=${options.disabled ?? false}
      aria-label=${options.label}
      @change=${onChange}
    />
    ${options.text ? html`<span>${options.text}</span>` : nothing}
  </label>`;
};

export const renderSpinner = (size: number): TemplateResult =>
  isDefined("ha-spinner")
    ? html`<ha-spinner
        class="spinner"
        size=${size <= 20 ? "tiny" : size <= 32 ? "small" : "medium"}
        style="--ha-spinner-size: ${size}px; --ha-spinner-indicator-size: ${size}px"
      ></ha-spinner>`
    : html`<span
        class="spinner ring"
        role="progressbar"
        style="width: ${size}px; height: ${size}px"
      ></span>`;

export const stopPropagation = (ev: Event) => ev.stopPropagation();
