// Form parts of the dialogs: the required name input, the area and entity
// pickers (each with a plain-HTML fallback), switch rows, and the shared form
// styles.
import { css, html, nothing, type TemplateResult } from "lit";
import { isDefined, renderSwitch } from "../elements";
import { compareNames, domainOf } from "../model";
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

export interface EntityFieldOptions {
  label: string;
  value: string | undefined;
  /** The entity domains on offer. */
  domains: readonly string[];
  exclude: string[];
  /** When set, only these entities are on offer. */
  include?: string[];
  onChange: (value: string | undefined) => void;
}

// One picker is open at a time; keeping the selector object while its content
// is unchanged spares ha-selector from reloading on every state update.
let lastEntitySelector: { key: string; selector: object } | undefined;

const entitySelector = (options: EntityFieldOptions): object => {
  const config = {
    filter: [{ domain: [...options.domains] }],
    exclude_entities: options.exclude,
    ...(options.include ? { include_entities: options.include } : {}),
  };
  const key = JSON.stringify(config);
  if (lastEntitySelector?.key !== key) {
    lastEntitySelector = { key, selector: { entity: config } };
  }
  return lastEntitySelector.selector;
};

export const renderEntityField = (
  hass: HomeAssistant,
  options: EntityFieldOptions,
): TemplateResult => {
  if (isDefined("ha-selector")) {
    return html`<ha-selector
      .hass=${hass}
      .selector=${entitySelector(options)}
      .value=${options.value}
      .label=${options.label}
      .required=${false}
      @value-changed=${(ev: CustomEvent<{ value?: string }>) =>
        options.onChange(ev.detail.value || undefined)}
    ></ha-selector>`;
  }
  const exclude = new Set(options.exclude);
  const include = options.include ? new Set(options.include) : undefined;
  const label = (entityId: string) =>
    hass.states[entityId]?.attributes.friendly_name ?? entityId;
  const entities = Object.keys(hass.states)
    .filter(
      (entityId) =>
        options.domains.includes(domainOf(entityId)) &&
        !exclude.has(entityId) &&
        (!include || include.has(entityId)),
    )
    .sort((a, b) => compareNames(label(a), label(b)));
  return html`<label class="field">
    <span class="label">${options.label}</span>
    <select
      .value=${options.value ?? ""}
      @change=${(ev: Event) =>
        options.onChange((ev.target as HTMLSelectElement).value || undefined)}
    >
      <option value="">—</option>
      ${entities.map(
        (entityId) =>
          html`<option value=${entityId} ?selected=${entityId === options.value}
            >${label(entityId)} (${entityId})</option
          >`,
      )}
    </select>
  </label>`;
};

export interface SwitchRowOptions {
  checked: boolean;
  label: string;
  /** Explanation under the label. */
  help?: string;
  onChange: (checked: boolean) => void;
}

export const renderSwitchRow = (options: SwitchRowOptions): TemplateResult =>
  html`<div class="switch-row">
    ${renderSwitch({
      checked: options.checked,
      label: options.label,
      onChange: options.onChange,
    })}
    <div class="switch-text">
      ${options.help
        ? html`<div>${options.label}</div>
            <div class="secondary">${options.help}</div>`
        : options.label}
    </div>
  </div>`;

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
  .divider {
    height: 1px;
    background: var(--divider-color);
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
  .switch-row > .switch {
    flex: none;
    margin-top: 2px;
  }
  .switch-text {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding-top: 2px;
  }
`;
