// Form fields of the create and edit dialogs: the required name input and the
// area picker, each with a plain-HTML fallback, plus the shared form styles.
import { css, html, nothing, type TemplateResult } from "lit";
import { isDefined } from "../elements";
import { compareNames } from "../model";
import type { HomeAssistant } from "../types";

/** Matches the name field (ha-input or the fallback's input) of the form. */
const NAME_FIELD = ".name, .field input";

export interface NameFieldOptions {
  label: string;
  value: string;
  /** Shown as the field's hint while set. */
  error?: string;
  onInput: (value: string) => void;
}

export const renderNameField = (options: NameFieldOptions): TemplateResult => {
  const onInput = (ev: Event) =>
    options.onInput((ev.target as HTMLInputElement).value);
  if (isDefined("ha-input")) {
    return html`<ha-input
      class="name"
      .label=${options.label}
      .value=${options.value}
      required
      autofocus
      .hint=${options.error ?? ""}
      @input=${onInput}
    ></ha-input>`;
  }
  return html`<label class="field">
    <span class="label">${options.label} *</span>
    <input type="text" .value=${options.value} required autofocus @input=${onInput} />
    ${options.error
      ? html`<span class="helper error">${options.error}</span>`
      : nothing}
  </label>`;
};

export interface AreaFieldOptions {
  label: string;
  value: string | undefined;
  onChange: (value: string | undefined) => void;
}

export const renderAreaField = (
  hass: HomeAssistant,
  options: AreaFieldOptions,
): TemplateResult => {
  if (isDefined("ha-selector")) {
    return html`<ha-selector
      .hass=${hass}
      .selector=${{ area: {} }}
      .value=${options.value}
      .label=${options.label}
      .required=${false}
      @value-changed=${(ev: CustomEvent<{ value?: string }>) =>
        options.onChange(ev.detail.value || undefined)}
    ></ha-selector>`;
  }
  const areas = Object.values(hass.areas).sort((a, b) =>
    compareNames(a.name, b.name),
  );
  return html`<label class="field">
    <span class="label">${options.label}</span>
    <select
      .value=${options.value ?? ""}
      @change=${(ev: Event) =>
        options.onChange((ev.target as HTMLSelectElement).value || undefined)}
    >
      <option value="">—</option>
      ${areas.map(
        (area) =>
          html`<option
            value=${area.area_id}
            ?selected=${area.area_id === options.value}
            >${area.name}</option
          >`,
      )}
    </select>
  </label>`;
};

/** Enter pressed in the name field (not in a picker): submits the form. */
export const isEnterInNameField = (ev: KeyboardEvent): boolean => {
  const target = ev.target as HTMLElement;
  return (
    ev.key === "Enter" &&
    target.closest?.(NAME_FIELD) != null &&
    !target.matches?.("select, ha-selector, ha-selector *")
  );
};

export const focusNameField = (root: ParentNode) => {
  root.querySelector<HTMLElement>(NAME_FIELD)?.focus();
};

export const formStyles = css`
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
`;
