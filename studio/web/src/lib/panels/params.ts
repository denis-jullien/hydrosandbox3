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

/** The words of a value `value` that the person typed for `row` when it is outside the range
 *  of the row: the value goes to the nearest end of the range, and the words say which. Null
 *  for a value in the range. */
export function outsideWords(row: ParamRow, value: number): string | null {
  if (value >= row.low && value <= row.high) return null;
  const used = rounded(value, row.low, row.high);
  return `${value} is outside ${row.low} to ${row.high}: ${used} is used`;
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

/** Whether a picture passed: none on the page yet, the last picture failed (its load or its
 *  shape), or the last picture is good. The card says it when it has no row. */
export type Load = "none" | "failed" | "good";

/** The words of the card when it has no row. */
export function noRowsWords(load: Load): string {
  if (load === "none")
    return "no load has passed yet: the parameters show after a good load";
  if (load === "failed")
    return "the last picture failed: the parameters show after a good picture";
  return "the craft file asks for no parameter";
}

/** The time after which a change that waits says what it waits for. */
export const WAIT_WORDS_MS = 500;

/** The words of a change that waits: the job that runs now (`running`), or the picture. */
export function waitWords(running: string | null): string {
  return running === null
    ? "the change waits for the new picture"
    : `the change waits for the job ${running}`;
}

/** The keys that move a slider. */
const SLIDER_KEYS = [
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
  "Home",
  "End",
  "PageUp",
  "PageDown",
];

/** True when the key `key` moves a slider. */
export function isSliderKey(key: string): boolean {
  return SLIDER_KEYS.includes(key);
}

/** The count of the digits after the point of `value` as it is written. */
function placesOf(value: number): number {
  const [, places = ""] = String(value).split(".");
  return String(value).includes("e-") ? 20 : places.length;
}

/** The value of `row` put on the nearest step of its slider, rounded to its digits: the value
 *  that the slider gives when it only puts the value of the row on a step. As the slider of
 *  the kit does: each step is rounded to the digits of the step, and a value exactly between
 *  two steps goes to the lower step. */
export function onStep(row: ParamRow): number {
  const places = Math.min(20, placesOf(row.step));
  const step = (k: number) => Number((row.low + k * row.step).toFixed(places));
  // a value outside the range goes to the nearest end first
  const value = Math.min(row.high, Math.max(row.low, row.value));
  const below = Math.floor((value - row.low) / row.step);
  let nearest = row.low;
  let distance = Infinity;
  for (const k of [below - 1, below, below + 1, below + 2]) {
    const each = step(k);
    if (each < row.low || each > row.high) continue;
    if (Math.abs(value - each) < distance) {
      distance = Math.abs(value - each);
      nearest = each;
    }
  }
  return rounded(nearest, row.low, row.high);
}
