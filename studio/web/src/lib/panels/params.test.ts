// The parameters card: its rows and its list of the sets from the `params` message (params.ts),
// and the card itself (ParametersCard.svelte) mounted with no 3-D view.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import type { ParamsMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { ParamChanges } from "#lib/state/params.svelte.ts";
import { recordedOf } from "#lib/testing/record.ts";
import ParametersCard from "./ParametersCard.svelte";
import {
  digitsOf,
  NO_SET_IN_USE,
  paramRows,
  paramsShown,
  rounded,
  rowsOff,
  setChoices,
  valueOf,
  WRITTEN,
} from "./params.ts";

/** The params of the open of the small craft: no params file. */
const open = recordedOf("small", "params", 1);
/** With a params file: the sets `ok` and `old`, the set `old` in use (it names a parameter
 *  that the craft does not ask: the load failed). */
const renamed: ParamsMessage = {
  ...open,
  exists: true,
  digest: "a".repeat(64),
  use: "old",
  sets: ["ok", "old"],
};
const none = () => null;

test("one row for each parameter, with its range, its value and the digits of a 1000th of its range", () => {
  const rows = paramRows(open, none);
  expect(
    rows.map((row) => [row.name, row.low, row.high, row.value, row.text]),
  ).toEqual([
    ["mass_kg", 8, 20, 12, "12.00"],
    ["twist_deg", -3, 3, 0, "0.000"],
  ]);
  expect(rows[0].step).toBeCloseTo(0.012, 12);
  expect(rows.map((row) => row.off)).toEqual([false, false]);
  // the value that the person chose and that waits is shown, not the value of the message
  expect(
    paramRows(open, (name) => (name === "mass_kg" ? 13.5 : null))[0],
  ).toMatchObject({ value: 13.5, text: "13.50" });
});

test("a value is clamped to its range and rounded to the digits of the step: no long tail of digits in the file", () => {
  expect(digitsOf(45, 75)).toBe(2);
  expect(digitsOf(-5, 5)).toBe(2);
  expect(digitsOf(0, 1)).toBe(3);
  expect(digitsOf(0, 2000)).toBe(0);
  // a value of the slider: the low end and a count of steps
  expect(45 + 134 * 0.03).not.toBe(49.02);
  expect(rounded(45 + 134 * 0.03, 45, 75)).toBe(49.02);
  expect(rounded(55.53000000000001, 45, 75)).toBe(55.53);
  expect(rounded(80, 45, 75)).toBe(75);
  expect(rounded(-9, -5, 5)).toBe(-5);
  // a typed text: a number, or null
  expect(valueOf(" 13.5 ")).toBe(13.5);
  expect(valueOf("1e1")).toBe(10);
  expect(valueOf("")).toBe(null);
  expect(valueOf("abc")).toBe(null);
  expect(valueOf("Infinity")).toBe(null);
});

test("the list of the sets starts with the written values; the set in use is chosen", () => {
  expect(setChoices(open)).toEqual([{ set: null, label: WRITTEN }]);
  expect(setChoices(renamed)).toEqual([
    { set: null, label: WRITTEN },
    { set: "ok", label: "ok" },
    { set: "old", label: "old" },
  ]);
});

test("the rows are off when the file has a set default and no set in use; the card shows when it has something", () => {
  const waiting = { ...renamed, use: null, sets: ["default", "ok"] };
  expect(rowsOff(waiting)).toBe(true);
  expect(paramRows(waiting, none).every((row) => row.off)).toBe(true);
  expect(rowsOff({ ...waiting, sets: ["ok"] })).toBe(false);
  expect(rowsOff(renamed)).toBe(false);
  expect(paramsShown(null)).toBe(false);
  expect(paramsShown(open)).toBe(true);
  expect(paramsShown({ ...open, parameters: [] })).toBe(false);
  expect(paramsShown({ ...open, parameters: [], sets: ["ok"] })).toBe(true);
});

let card: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (card !== null) unmount(card);
  card = null;
  document.body.innerHTML = "";
});

function mounted(params: ParamsMessage) {
  const sent: [string, number][] = [];
  const used: (string | null)[] = [];
  const changes = new ParamChanges((name, value) => sent.push([name, value]));
  // the session holds the params message, as on the page
  const session = new Session();
  session.receive(params, {});
  card = mount(ParametersCard, {
    target: document.body,
    props: {
      get params() {
        return session.params!;
      },
      changes,
      onuse: (set: string | null) => used.push(set),
    },
  });
  flushSync();
  return { sent, used, changes, session };
}

const input = (name: string) =>
  document.querySelector<HTMLInputElement>(`[data-param="${name}"] input`)!;

test("a number sends at Enter or when the field loses the focus, one time; a new params message sends nothing", () => {
  const { sent, session } = mounted(open);
  const field = input("mass_kg");
  expect(field.value).toBe("12.00");
  field.value = "13.456";
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  field.dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([["mass_kg", 13.46]]);
  expect(input("mass_kg").value).toBe("13.46");
  // a text that is not a number: the field shows the value again
  field.value = "heavy";
  field.dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(input("mass_kg").value).toBe("13.46");
  // the server changes the values (an editor wrote the file): no send
  session.receive(
    {
      ...open,
      parameters: open.parameters.map((p) => ({ ...p, value: p.low })),
    },
    {},
  );
  flushSync();
  expect(sent).toHaveLength(1);
  expect(document.querySelectorAll('[role="slider"]')).toHaveLength(2);
});

test("a refusal shows under the card title; with the load that failed the list of the sets still works", () => {
  const { used } = mounted({ ...renamed, refused: NO_SET_IN_USE });
  const words = document.querySelector("[data-params-refused]")!;
  expect(words.textContent).toContain(NO_SET_IN_USE);
  const trigger =
    document.querySelector<HTMLButtonElement>("[data-params-sets]")!;
  expect(trigger.textContent).toContain("set: old");
  expect(trigger.disabled).toBe(false);
  trigger.dispatchEvent(
    new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
  );
  flushSync();
  const items = [
    ...document.querySelectorAll<HTMLElement>('[role="menuitemradio"]'),
  ];
  expect(items.map((item) => item.textContent?.trim())).toEqual([
    WRITTEN,
    "ok",
    "old",
  ]);
  items[1].click();
  flushSync();
  expect(used).toEqual(["ok"]);
});

test("a value that is not on a step of the slider sends nothing: only a move of the person sends", () => {
  const offStep = (value: number): ParamsMessage => ({
    ...open,
    parameters: open.parameters.map((p, k) => (k === 0 ? { ...p, value } : p)),
  });
  const { sent, session } = mounted(offStep(12.005));
  session.receive(offStep(13.005), {});
  flushSync();
  expect(sent).toEqual([]);
  // a key on the slider moves it one step
  const thumb = document.querySelector<HTMLElement>(
    '[data-param="mass_kg"] [role="slider"]',
  )!;
  thumb.dispatchEvent(
    new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }),
  );
  flushSync();
  expect(sent).toHaveLength(1);
  expect(sent[0][0]).toBe("mass_kg");
  expect(sent[0][1]).toBeGreaterThan(13.005);
});
