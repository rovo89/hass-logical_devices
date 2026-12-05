// Shared styles: HA tokens with fallback values, and the plain-HTML fallbacks
// of the HA elements the panel uses when they are not defined on the page.
import { css } from "lit";

export const tokens = css`
  :host {
    font-family: var(
      --ha-font-family-body,
      var(--paper-font-body1_-_font-family, Roboto, Noto, sans-serif)
    );
    font-size: var(--ha-font-size-m, 14px);
    line-height: var(--ha-line-height-normal, 1.4);
    color: var(--primary-text-color);
    -webkit-font-smoothing: var(--ha-font-smoothing, antialiased);
  }
  * {
    box-sizing: border-box;
  }
  a {
    color: var(--primary-color);
  }
  .secondary {
    color: var(--secondary-text-color);
    font-size: var(--ha-font-size-s, 12px);
  }
  .warning-text {
    color: var(--warning-color);
  }
  .error-text {
    color: var(--error-color);
  }
  .dimmed {
    opacity: 0.6;
  }
  .nowrap {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .svg-icon {
    display: inline-block;
    width: var(--mdc-icon-size, 24px);
    height: var(--mdc-icon-size, 24px);
    fill: currentColor;
    vertical-align: middle;
    flex-shrink: 0;
  }
  ha-svg-icon {
    flex-shrink: 0;
  }
`;

export const chipStyle = css`
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 24px;
    padding: 0 8px;
    border-radius: 12px;
    border: 1px solid var(--outline-color, var(--divider-color));
    font-size: var(--ha-font-size-s, 12px);
    line-height: 1;
    color: var(--primary-text-color);
    background: transparent;
    white-space: nowrap;
    --mdc-icon-size: 16px;
    cursor: default;
  }
  button.chip {
    cursor: pointer;
    font-family: inherit;
  }
  button.chip:hover {
    background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.06);
  }
  .chip.active {
    border-color: var(--primary-color);
    color: var(--primary-color);
    background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.08);
  }
  .sigma {
    color: var(--secondary-text-color);
    --mdc-icon-size: 14px;
    width: 14px;
    height: 14px;
    vertical-align: -2px;
  }
`;

export const spinnerStyle = css`
  .spinner {
    display: inline-block;
    color: var(--primary-color);
    flex-shrink: 0;
  }
  .spinner.ring {
    border-radius: 50%;
    border: 3px solid rgba(var(--rgb-primary-color, 3, 169, 244), 0.25);
    border-top-color: var(--primary-color);
    animation: ld-spin 1s linear infinite;
  }
  @keyframes ld-spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spinner.ring {
      animation: none;
    }
  }
`;

export const buttonFallbackStyle = css`
  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 40px;
    padding: 0 16px;
    border-radius: 9999px;
    border: 1px solid transparent;
    font: inherit;
    font-size: var(--ha-font-size-m, 14px);
    font-weight: var(--ha-font-weight-medium, 500);
    cursor: pointer;
    white-space: nowrap;
    color: var(--primary-color);
    background: transparent;
    position: relative;
    text-decoration: none;
  }
  .btn.size-s {
    height: 32px;
    padding: 0 12px;
  }
  .btn.size-l {
    height: 48px;
    font-size: var(--ha-font-size-l, 16px);
  }
  .btn:hover:not(:disabled) {
    background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.08);
  }
  .btn.filled {
    background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.15);
  }
  .btn.accent {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  .btn.accent:hover:not(:disabled) {
    background: var(--dark-primary-color, var(--primary-color));
  }
  .btn.outlined {
    border-color: var(--outline-color, var(--divider-color));
  }
  .btn.danger {
    color: var(--error-color);
  }
  .btn.danger.accent {
    background: var(--error-color);
    color: var(--text-primary-color, #fff);
  }
  .btn.danger:hover:not(:disabled) {
    background: rgba(var(--rgb-error-color, 219, 68, 55), 0.08);
  }
  .btn.neutral {
    color: var(--primary-text-color);
  }
  .btn:disabled {
    color: var(--disabled-text-color);
    cursor: default;
    background: transparent;
  }
  .btn.accent:disabled {
    background: var(--disabled-text-color);
    color: var(--text-primary-color, #fff);
  }
  .btn-spinner .svg-icon,
  .btn-spinner ha-svg-icon {
    animation: ld-spin 1s linear infinite;
  }
  .icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 40px;
    height: 40px;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: inherit;
    cursor: pointer;
    flex-shrink: 0;
  }
  .icon-btn:hover:not(:disabled) {
    background: rgba(var(--rgb-primary-text-color, 0, 0, 0), 0.08);
  }
  .icon-btn:disabled {
    color: var(--disabled-text-color);
    cursor: default;
  }
  .icon-btn:focus-visible,
  .btn:focus-visible {
    outline: 2px solid var(--primary-color);
    outline-offset: 2px;
  }
`;

export const switchFallbackStyle = css`
  .switch {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    cursor: pointer;
    min-height: 40px;
  }
  .switch.disabled {
    cursor: default;
    opacity: 0.5;
  }
  .switch input {
    position: absolute;
    opacity: 0;
    width: 0;
    height: 0;
  }
  .switch .track {
    position: relative;
    width: 36px;
    height: 14px;
    border-radius: 7px;
    background: var(--switch-unchecked-track-color, #9e9e9e);
    transition: background 0.15s;
    flex-shrink: 0;
  }
  .switch .thumb {
    position: absolute;
    top: -3px;
    left: 0;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--switch-unchecked-button-color, #fafafa);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
    transition: transform 0.15s;
  }
  .switch input:checked + .track {
    background: var(--switch-checked-track-color, var(--primary-color));
    opacity: 0.6;
  }
  .switch input:checked + .track .thumb {
    background: var(--switch-checked-button-color, var(--primary-color));
    transform: translateX(16px);
  }
  .switch input:focus-visible + .track {
    outline: 2px solid var(--primary-color);
    outline-offset: 4px;
  }
  .checkbox {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    cursor: pointer;
    min-height: 40px;
  }
  .checkbox input {
    width: 18px;
    height: 18px;
    accent-color: var(--primary-color);
    margin: 0;
  }
`;

export const fieldFallbackStyle = css`
  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    width: 100%;
  }
  .field > span.label {
    font-size: var(--ha-font-size-s, 12px);
    color: var(--secondary-text-color);
  }
  .field input,
  .field select {
    width: 100%;
    height: 56px;
    padding: 0 16px;
    border: none;
    border-bottom: 1px solid var(--outline-color, var(--divider-color));
    border-radius: 4px 4px 0 0;
    background: var(
      --mdc-text-field-fill-color,
      var(--secondary-background-color)
    );
    color: var(--primary-text-color);
    font: inherit;
    font-size: var(--ha-font-size-l, 16px);
  }
  .field input:focus,
  .field select:focus {
    outline: none;
    border-bottom: 2px solid var(--primary-color);
  }
  .field select:disabled,
  .field input:disabled {
    color: var(--disabled-text-color);
  }
  .field .helper {
    font-size: var(--ha-font-size-s, 12px);
    color: var(--secondary-text-color);
    padding: 0 16px;
  }
  .field .helper.error {
    color: var(--error-color);
  }
`;

export const cardStyle = css`
  .card {
    background: var(--ha-card-background, var(--card-background-color));
    border-radius: var(--ha-card-border-radius, 12px);
    border: var(--ha-card-border-width, 1px) solid
      var(--ha-card-border-color, var(--divider-color));
    box-shadow: var(--ha-card-box-shadow, none);
    color: var(--primary-text-color);
  }
`;

export const fallbackStyles = [
  tokens,
  chipStyle,
  spinnerStyle,
  buttonFallbackStyle,
  switchFallbackStyle,
  fieldFallbackStyle,
  cardStyle,
];
