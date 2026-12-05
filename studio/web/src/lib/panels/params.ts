// The rules of the parameters card (ParametersCard.svelte): the list of the sets and a row for
// each parameter of the `params` message. The server gives the values, the ranges and the sets;
// the page only chooses how many digits to show and rounds a value that the person chose to
// them. The slider of a row has 1000 steps of its range.
import type { ParamsMessage } from "#lib/link/protocol.ts";

/** The first choice of the list of the sets: no set, the values written in the craft file. */
export const WRITTEN = "(written values)";
/** The words of the card while its rows are off: the server refuses a change then (the same
 *  words as its refusal). */
export const NO_SET_IN_USE = "choose a set first: no set is in use";
/** The count of the steps of a slider. */
export const STEPS = 1000;

/** One choice of the list of the sets: a set, or null for the written values. */
export type SetChoice = { set: string | null; label: string };

/** A row of the card: the name of the parameter, its range, the step of its slider, the digits
 *  of its value, the value shown and its text, and `off` while a change cannot be written. */
export type ParamRow = {
  name: string;
  low: number;
  high: number;
  step: number;
  digits: number;
  value: number;
  text: string;
  off: boolean;
};

/** The choices of the list of the sets: the written values, then each set of the file. The page
 *  makes no set and deletes none: the person edits the params file for that. */
export function setChoices(params: ParamsMessage): SetChoice[] {
  return [
    { set: null, label: WRITTEN },
    ...params.sets.map((set) => ({ set, label: set })),
  ];
}

/** True while a change of a value cannot be written: the file has a set `default` and no set
 *  is in use (the server does not choose a set for the person). */
export function rowsOff(params: ParamsMessage): boolean {
  return params.use === null && params.sets.includes("default");
}

/** True when the card has something to show: a parameter, a set, or a refusal. */
export function paramsShown(params: ParamsMessage | null): boolean {
  return (
    params !== null &&
    (params.parameters.length > 0 ||
      params.sets.length > 0 ||
      params.refused !== null)
  );
}

/** The count of the digits after the point that show one step of a slider of the range `low`
 *  to `high` (a 1000th of the range). */
export function digitsOf(low: number, high: number): number {
  return Math.max(0, Math.ceil(-Math.log10((high - low) / STEPS)));
}

/** `value` in the range `low` to `high`, rounded to the digits of the step (`digitsOf`). */
export function rounded(value: number, low: number, high: number): number {
  const clamped = Math.min(high, Math.max(low, value));
  return Number(clamped.toFixed(digitsOf(low, high)));
}

/** The number of a text that the person typed, or null when it is not a finite number. */
export function valueOf(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : null;
}

/** The rows of the card. `chosen(name)` gives the value that the person chose and that waits
 *  for its picture (`ParamChanges.chosen`), or null: the row shows the value of the message. */
export function paramRows(
  params: ParamsMessage,
  chosen: (name: string) => number | null,
): ParamRow[] {
  const off = rowsOff(params);
  return params.parameters.map(({ name, low, high, value }) => {
    const digits = digitsOf(low, high);
    const shown = chosen(name) ?? value;
    return {
      name,
      low,
      high,
      step: (high - low) / STEPS,
      digits,
      value: shown,
      text: shown.toFixed(digits),
      off,
    };
  });
}
