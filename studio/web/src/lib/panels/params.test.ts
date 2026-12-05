// The parameters card: its rows and its list of the sets from the `params` message (params.ts),
// and the card itself (ParametersCard.svelte) mounted with no 3-D view.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test, vi } from "vitest";
import type { ErrorMessage, ParamsMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { ParamChanges } from "#lib/state/params.svelte.ts";
import { recordedOf } from "#lib/testing/record.ts";
import ParametersCard from "./ParametersCard.svelte";
import {
  digitsOf,
  onStep,
  NO_SET_IN_USE,
  outsideWords,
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

type Extra = {
  load?: "none" | "failed" | "good";
  running?: string | null;
  error?: ErrorMessage | null;
};

function mounted(params: ParamsMessage, extra: Extra = {}) {
  const sent: [string, number][] = [];
  /** The set of each sent change, in the order of `sent`. */
  const sets: (string | null)[] = [];
  const used: (string | null)[] = [];
  const changes = new ParamChanges((name, value, set) => {
    sent.push([name, value]);
    sets.push(set);
  });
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
      load: extra.load ?? "good",
      running: extra.running ?? null,
      error: extra.error ?? null,
    },
  });
  flushSync();
  return { sent, sets, used, changes, session };
}

/** A params message of the small craft with the value `value` of the mass in the range `low`
 *  to `high`. */
const massOf = (value: number, low = 8, high = 20): ParamsMessage => ({
  ...open,
  parameters: open.parameters.map((p, k) =>
    k === 0 ? { ...p, value, low, high } : p,
  ),
});

const input = (name: string) =>
  document.querySelector<HTMLInputElement>(`[data-param="${name}"] input`)!;

test("a number sends at Enter or when the field loses the focus, one time; a new params message sends nothing", () => {
  const { sent, session } = mounted(open);
  const field = input("mass_kg");
  expect(field.value).toBe("12.00");
  field.value = "13.456";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  field.dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([["mass_kg", 13.46]]);
  expect(input("mass_kg").value).toBe("13.46");
  // a text that is not a number: the field shows the value again
  field.value = "heavy";
  field.dispatchEvent(new Event("input", { bubbles: true }));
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

test("a focus and a blur of a number field with no edit send nothing", () => {
  // the field shows 0.123: the value of the file has more digits than the field
  const { sent } = mounted(massOf(0.1234, 0, 1));
  const field = input("mass_kg");
  expect(field.value).toBe("0.123");
  field.focus();
  field.dispatchEvent(new FocusEvent("blur"));
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(sent).toEqual([]);
});

test("a params message does not replace the text that the person types", () => {
  const { sent, session, changes } = mounted(open);
  const field = input("mass_kg");
  field.focus();
  field.value = "13.4";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  flushSync();
  session.receive(massOf(9), {}); // an editor wrote the file
  flushSync();
  expect(input("mass_kg").value).toBe("13.4");
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(sent).toEqual([["mass_kg", 13.4]]);
  // the picture of the change came; with no edit, a params message gives its value to the
  // field
  changes.picture({
    type: "picture",
    picture: 1,
    state: "shape",
    cause: "param",
    files: [],
    t_s: 0,
  });
  session.receive(massOf(10), {});
  flushSync();
  expect(input("mass_kg").value).toBe("10.00");
});

test("a key that does not move the slider, a right click or a click beside it let no value of the server go as a change", () => {
  const { sent, session } = mounted(massOf(12.005));
  const place = document.querySelector<HTMLElement>(
    '[data-param="mass_kg"] .param-slider',
  )!;
  const thumb = place.querySelector<HTMLElement>('[role="slider"]')!;
  thumb.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Shift", bubbles: true }),
  );
  session.receive(massOf(13.005), {});
  flushSync();
  expect(sent).toEqual([]);
  thumb.dispatchEvent(
    new PointerEvent("pointerdown", { bubbles: true, button: 2 }),
  );
  session.receive(massOf(13.505), {});
  flushSync();
  expect(sent).toEqual([]);
  place.dispatchEvent(
    new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
  );
  session.receive(massOf(14.005), {});
  flushSync();
  expect(sent).toEqual([]);
});

test("while the slider moves, a value of the server that the slider puts on a step is not sent; a pointer up ends the move", () => {
  const { sent, session } = mounted(massOf(8));
  const thumb = document.querySelector<HTMLElement>(
    '[data-param="mass_kg"] [role="slider"]',
  )!;
  // the pointer goes down at the low end, the value of now: no change
  thumb.dispatchEvent(
    new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
  );
  flushSync();
  expect(sent).toEqual([]);
  session.receive(massOf(9.005), {}); // another page: the slider puts it on a step
  flushSync();
  expect(sent).toEqual([]);
  window.dispatchEvent(new PointerEvent("pointerup", { button: 0 }));
  session.receive(massOf(10.005), {});
  flushSync();
  expect(sent).toEqual([]);
});

test("the card says when no load passed, when the last picture failed, and when the craft asks for no parameter", () => {
  const empty = { ...renamed, parameters: [] };
  const words = () =>
    document.querySelector("[data-params-none]")?.textContent?.trim();
  mounted(empty, { load: "none" });
  expect(words()).toBe(
    "no load has passed yet: the parameters show after a good load",
  );
  unmount(card!);
  mounted(empty, { load: "failed" });
  expect(words()).toBe(
    "the last picture failed: the parameters show after a good picture",
  );
  unmount(card!);
  mounted(empty, { load: "good" });
  expect(words()).toBe("the craft file asks for no parameter");
});

test("a set with the name of the first choice is a second choice of the list", () => {
  mounted({ ...renamed, use: null, sets: [WRITTEN] });
  document
    .querySelector<HTMLButtonElement>("[data-params-sets]")!
    .dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
    );
  flushSync();
  expect(document.querySelectorAll('[role="menuitemradio"]')).toHaveLength(2);
});

test("a change that waits more than 0.5 s says what it waits for", () => {
  vi.useFakeTimers();
  try {
    const { changes } = mounted(open, { running: "mesh" });
    const field = input("mass_kg");
    field.value = "13";
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
    );
    flushSync();
    const words = () =>
      document.querySelector("[data-params-wait]")?.textContent?.trim() ?? null;
    vi.advanceTimersByTime(400);
    flushSync();
    expect(words()).toBe(null);
    vi.advanceTimersByTime(200);
    flushSync();
    expect(words()).toBe("the change waits for the job mesh");
    changes.picture({
      type: "picture",
      picture: 2,
      state: "shape",
      cause: "param",
      files: [],
      t_s: 0,
    });
    flushSync();
    expect(words()).toBe(null);
  } finally {
    vi.useRealTimers();
  }
});

test("an error of the params file shows under the card title", () => {
  const error: ErrorMessage = {
    type: "error",
    picture: 2,
    kind: "InvalidDefinition",
    message: "params file small.params.json: set 'old' names 'mass'",
    file: open.file,
    line: null,
    code: "c",
    t_s: 0,
  };
  mounted(renamed, { error });
  expect(document.querySelector("[data-params-error]")?.textContent).toContain(
    "names 'mass'",
  );
  unmount(card!);
  mounted(renamed, { error: { ...error, file: "small.py" } });
  expect(document.querySelector("[data-params-error]")).toBe(null);
});

/** `params` with the set `use` in use and the sets `sets`. */
const inUse = (
  params: ParamsMessage,
  use: string | null,
  sets: string[],
): ParamsMessage => ({ ...params, exists: true, use, sets });

test("a change sends the set in use that the card shows", () => {
  const { sent, sets } = mounted(inUse(open, "ballast", ["ballast"]));
  document
    .querySelector<HTMLElement>('[data-param="mass_kg"] [role="slider"]')!
    .dispatchEvent(
      new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }),
    );
  flushSync();
  expect(sent).toHaveLength(1);
  expect(sets).toEqual(["ballast"]);
});

test("a typed value keeps the set that the card showed when the person started to type", () => {
  const { sent, sets, session } = mounted(
    inUse(open, "default", ["ballast", "default"]),
  );
  const field = input("mass_kg");
  field.focus();
  field.value = "13";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  flushSync();
  // another page puts the set ballast in use while the person types
  session.receive(inUse(open, "ballast", ["ballast", "default"]), {});
  flushSync();
  field.value = "13.5";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(sent).toEqual([["mass_kg", 13.5]]);
  expect(sets).toEqual(["default"]); // the server refuses it: the set changed
});

test("a typed text that is again the shown text sends nothing", () => {
  const { sent } = mounted(massOf(0.1234, 0, 1));
  const field = input("mass_kg");
  field.focus();
  for (const text of ["0.12", "0.123"]) {
    field.value = text;
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }
  field.dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([]);
});

test("a typed text of a row that goes off is dropped: it is not sent later", () => {
  const { sent, session } = mounted(inUse(open, "default", ["default"]));
  const field = input("mass_kg");
  field.value = "13";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  flushSync();
  // another page puts no set in use: the rows are off; then the set default again
  session.receive(inUse(open, null, ["default"]), {});
  flushSync();
  session.receive(inUse(open, "default", ["default"]), {});
  flushSync();
  expect(input("mass_kg").value).toBe("12.00");
  input("mass_kg").dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([]);
});

test("a value exactly between two steps goes to the lower step, as the slider puts it", () => {
  const row = paramRows(massOf(0.0005, 0, 1), none)[0];
  expect(onStep(row)).toBe(0);
  expect(onStep({ ...row, value: 0.0006 })).toBe(0.001);
  // while the slider moves, the slider puts the value of the server on the lower step: no send
  const { sent, session } = mounted(massOf(0, 0, 1));
  document
    .querySelector<HTMLElement>('[data-param="mass_kg"] [role="slider"]')!
    .dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
    );
  session.receive(massOf(0.0005, 0, 1), {});
  flushSync();
  expect(sent).toEqual([]);
});

test("the key up of a key that does not move the slider does not end a drag", () => {
  const { sent } = mounted(massOf(8));
  const thumb = document.querySelector<HTMLElement>(
    '[data-param="mass_kg"] [role="slider"]',
  )!;
  thumb.dispatchEvent(
    new PointerEvent("pointerdown", { bubbles: true, button: 0 }),
  );
  thumb.dispatchEvent(
    new KeyboardEvent("keyup", { key: "Shift", bubbles: true }),
  );
  // the pointer moves to the right (the slider has no size here: it goes to the high end)
  document.dispatchEvent(
    new PointerEvent("pointermove", { bubbles: true, clientX: 10 }),
  );
  flushSync();
  expect(sent).toEqual([["mass_kg", 20]]);
});

test("a typed value keeps the written values as its set when another set comes in use while the person types", () => {
  const { sent, sets, session } = mounted(inUse(open, null, ["ballast"]));
  const field = input("mass_kg");
  field.focus();
  field.value = "1";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  flushSync();
  session.receive(inUse(open, "ballast", ["ballast"]), {});
  flushSync();
  field.value = "13";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(sent).toEqual([["mass_kg", 13]]);
  expect(sets).toEqual([null]);
});

test("a typed text that goes back to the shown text is not kept: a new value of the server shows and nothing is sent", () => {
  const { sent, session } = mounted(massOf(12));
  const field = input("mass_kg");
  field.focus();
  for (const text of ["13", "12.00"]) {
    field.value = text;
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }
  flushSync();
  session.receive(massOf(10), {}); // an editor wrote the file
  flushSync();
  expect(input("mass_kg").value).toBe("10.00");
  input("mass_kg").dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([]);
});

test("a value of the server outside the range goes to the nearest end of the range", () => {
  const row = paramRows(massOf(12), none)[0];
  expect(onStep({ ...row, value: 100 })).toBe(20);
  expect(onStep({ ...row, value: -50 })).toBe(8);
});

test("the words of a typed value outside the range say the value that is used", () => {
  const row = paramRows(massOf(60, 45, 75), none)[0];
  expect(outsideWords(row, 95)).toBe("95 is outside 45 to 75: 75 is used");
  expect(outsideWords(row, -3.5)).toBe("-3.5 is outside 45 to 75: 45 is used");
  expect(outsideWords(row, 60)).toBe(null);
  expect(outsideWords(row, 75)).toBe(null);
});

test("a typed value outside the range shows words under its row until the next change of that row", () => {
  const { sent } = mounted(massOf(12));
  const words = () =>
    [...document.querySelectorAll("[data-params-outside]")].map((each) => [
      each.getAttribute("data-params-outside"),
      each.textContent?.trim(),
    ]);
  const typedIn = (text: string) => {
    const field = input("mass_kg");
    field.value = text;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
    );
    flushSync();
  };
  expect(words()).toEqual([]);
  typedIn("95");
  expect(sent).toEqual([["mass_kg", 20]]);
  expect(words()).toEqual([["mass_kg", "95 is outside 8 to 20: 20 is used"]]);
  // the row shows 20 now: the same value sends nothing, and the words stay
  typedIn("40");
  expect(sent).toHaveLength(1);
  expect(words()).toEqual([["mass_kg", "40 is outside 8 to 20: 20 is used"]]);
  typedIn("13");
  expect(words()).toEqual([]);
});

test("the words of a typed value outside the range go when the value or the range of the row changes from outside", () => {
  const { sent, session } = mounted(massOf(20));
  const field = input("mass_kg");
  field.value = "95";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(sent).toEqual([]); // the row is at 20 already
  const words = () => document.querySelectorAll("[data-params-outside]");
  expect(words()).toHaveLength(1);
  session.receive(massOf(20, 8, 30), {}); // the craft file changed the range
  flushSync();
  expect(words()).toHaveLength(0);
  session.receive(massOf(30, 8, 30), {});
  flushSync();
  field.value = "95";
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.dispatchEvent(new FocusEvent("blur"));
  flushSync();
  expect(sent).toEqual([]); // the row is at 30 already
  expect(words()).toHaveLength(1);
  session.receive(massOf(10, 8, 30), {}); // an editor wrote the file
  flushSync();
  expect(words()).toHaveLength(0);
});
