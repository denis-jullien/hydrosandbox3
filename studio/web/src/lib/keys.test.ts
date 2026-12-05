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
  // F8 has no action
  expect(actionOfKey({ key: "F8" })).toBe(null);
});

test("Ctrl+K opens Quick find; K alone, Ctrl+Shift+K and Ctrl+Alt+K do not", () => {
  expect(actionOfKey({ key: "k", ctrlKey: true })).toBe("quick_find");
  // Caps Lock gives the capital letter
  expect(actionOfKey({ key: "K", ctrlKey: true })).toBe("quick_find");
  expect(actionOfKey({ key: "k" })).toBe(null);
  expect(actionOfKey({ key: "K", ctrlKey: true, shiftKey: true })).toBe(null);
  expect(actionOfKey({ key: "k", ctrlKey: true, altKey: true })).toBe(null);
  expect(actionOfKey({ key: "k", ctrlKey: true, metaKey: true })).toBe(null);
  expect(actionOfKey({ key: "k", ctrlKey: true, repeat: true })).toBe(null);
  expect(KEY_MAP["Ctrl+k"]).toBe("quick_find");
});

test("the actions of the page: F9 and Quick find", () => {
  expect(Object.keys(ACTIONS).sort()).toEqual(["quick_find", "toggle_panels"]);
});

test("the key of an action is in its words for a title", () => {
  expect(keyOf("toggle_panels")).toBe("F9");
  expect(keyOf("quick_find")).toBe("Ctrl K"); // the words of a title
  expect(ACTIONS.quick_find).toBe(
    "Find a row of the tree or a tool by its name",
  );
});

test("the handler runs the action of the key and stops the default of the browser", () => {
  const run = {
    toggle_panels: vi.fn(),
    quick_find: vi.fn(),
  };
  const handle = keyHandler(run);
  const event = new KeyboardEvent("keydown", { key: "F9", cancelable: true });
  handle(event);
  expect(run.toggle_panels).toHaveBeenCalledTimes(1);
  expect(event.defaultPrevented).toBe(true);
  // F8 runs nothing, and the browser keeps it
  const f8 = new KeyboardEvent("keydown", { key: "F8", cancelable: true });
  handle(f8);
  expect(f8.defaultPrevented).toBe(false);
  const other = new KeyboardEvent("keydown", { key: "x", cancelable: true });
  handle(other);
  expect(run.toggle_panels).toHaveBeenCalledTimes(1);
  expect(other.defaultPrevented).toBe(false);
  // the browser does not take Ctrl+K (its search bar)
  const find = new KeyboardEvent("keydown", {
    key: "k",
    ctrlKey: true,
    cancelable: true,
  });
  handle(find);
  expect(run.quick_find).toHaveBeenCalledTimes(1);
  expect(find.defaultPrevented).toBe(true);
});
