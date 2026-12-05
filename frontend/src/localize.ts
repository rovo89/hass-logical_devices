import { de } from "./translations/de";
import { en } from "./translations/en";
import type { HomeAssistant } from "./types";

export type Language = "de" | "en";

export type LocalizeFunc = (
  key: string,
  values?: Record<string, string | number>,
) => string;

const TABLES: Record<Language, Record<string, string>> = { de, en };

/** German when the user's language starts with "de", English otherwise. */
export const languageOf = (hass: HomeAssistant | undefined): Language => {
  const language = hass?.language ?? hass?.locale?.language ?? "en";
  return language.toLowerCase().startsWith("de") ? "de" : "en";
};

// HA's own strings for the common actions, so they match the rest of the UI.
const HA_COMMON_KEYS: Record<string, string> = {
  "common.cancel": "ui.common.cancel",
  "common.save": "ui.common.save",
  "common.close": "ui.common.close",
  "common.back": "ui.common.back",
  "common.menu": "ui.common.menu",
  "common.add": "ui.common.add",
  "action.delete": "ui.common.delete",
};

const fill = (text: string, values?: Record<string, string | number>) =>
  values
    ? text.replace(/\{(\w+)\}/g, (match, name: string) =>
        name in values ? String(values[name]) : match,
      )
    : text;

export const createLocalize = (
  hass: HomeAssistant | undefined,
): LocalizeFunc => {
  const table = TABLES[languageOf(hass)];
  return (key, values) => {
    const haKey = HA_COMMON_KEYS[key];
    if (haKey && hass) {
      const fromHass = hass.localize(haKey);
      if (fromHass) {
        return fromHass;
      }
    }
    const text = table[key] ?? en[key];
    return text === undefined ? key : fill(text, values);
  };
};
