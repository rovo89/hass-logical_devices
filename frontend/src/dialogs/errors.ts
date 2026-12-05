// What a dialog does with a failed command: validation errors of the backing
// entity go inline under the picker, a vanished object becomes a toast plus a
// refetch, anything else a toast with the message.
import { fireInternal, showToast } from "../elements";
import type { LocalizeFunc } from "../localize";
import { isWsError } from "../types";

export interface CommandFailure {
  /** Text for the error line under the picker. */
  inline?: string;
  /** The dialog should close. */
  close?: boolean;
}

export const handleCommandError = (
  host: HTMLElement,
  t: LocalizeFunc,
  error: unknown,
): CommandFailure => {
  if (isWsError(error)) {
    if (
      error.code === "invalid_backing_entity" ||
      error.code === "invalid_running_total_backing"
    ) {
      return { inline: t(`error.${error.code}`) };
    }
    if (error.code === "not_found") {
      showToast(host, t("error.not_found"));
      fireInternal(host, "refetch");
      return { close: true };
    }
  }
  showToast(
    host,
    t("error.generic", {
      message: isWsError(error) ? error.message : String(error),
    }),
  );
  return {};
};
