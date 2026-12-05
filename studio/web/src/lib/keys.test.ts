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
  expect(actionOfKey({ key: "F8" })).toBe("toggle_code");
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

test("the actions of the page: F8, F9 and Quick find", () => {
  expect(Object.keys(ACTIONS).sort()).toEqual([
    "quick_find",
    "toggle_code",
    "toggle_panels",
  ]);
  expect(ACTIONS.toggle_code).toBe(
    "Open the code card at the line of the selected thing, or close it",
  );
});

test("the key of an action is in its words for a title", () => {
  expect(keyOf("toggle_panels")).toBe("F9");
  expect(keyOf("toggle_code")).toBe("F8");
  expect(keyOf("quick_find")).toBe("Ctrl K"); // the words of a title
  expect(ACTIONS.quick_find).toBe(
    "Find a row of the tree or a tool by its name",
  );
});

test("the handler runs the action of the key and stops the default of the browser", () => {
  const run = {
    toggle_panels: vi.fn(),
    toggle_code: vi.fn(),
    quick_find: vi.fn(),
  };
  const handle = keyHandler(run);
  const event = new KeyboardEvent("keydown", { key: "F9", cancelable: true });
  handle(event);
  expect(run.toggle_panels).toHaveBeenCalledTimes(1);
  expect(event.defaultPrevented).toBe(true);
  const code = new KeyboardEvent("keydown", { key: "F8", cancelable: true });
  handle(code);
  expect(run.toggle_code).toHaveBeenCalledTimes(1);
  expect(code.defaultPrevented).toBe(true);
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
