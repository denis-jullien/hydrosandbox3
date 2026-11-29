import { expect, test, vi } from "vitest";
import { ACTIONS, actionOfKey, KEY_MAP, keyHandler, keyOf } from "./keys.ts";

test("each key of the map names an action of the table", () => {
  for (const action of Object.values(KEY_MAP))
    expect(ACTIONS[action]).toBeDefined();
  expect(actionOfKey({ key: "F9" })).toBe("toggle_panels");
  expect(actionOfKey({ key: "F9", ctrlKey: true })).toBe(null);
  expect(actionOfKey({ key: "a" })).toBe(null);
  // a held key repeats its keydown: the action runs one time only
  expect(actionOfKey({ key: "F9", repeat: true })).toBe(null);
  expect(actionOfKey({ key: "F8" })).toBe("show_text");
});

test("the key of an action is in its words for a title", () => {
  expect(keyOf("show_text")).toBe("F8");
  expect(keyOf("toggle_panels")).toBe("F9");
});

test("the handler runs the action of the key and stops the default of the browser", () => {
  const run = { toggle_panels: vi.fn(), show_text: vi.fn() };
  const handle = keyHandler(run);
  const event = new KeyboardEvent("keydown", { key: "F9", cancelable: true });
  handle(event);
  expect(run.toggle_panels).toHaveBeenCalledTimes(1);
  expect(event.defaultPrevented).toBe(true);
  const other = new KeyboardEvent("keydown", { key: "x", cancelable: true });
  handle(other);
  expect(run.toggle_panels).toHaveBeenCalledTimes(1);
  expect(other.defaultPrevented).toBe(false);
});
