import { expect, test } from "vitest";
import { PanelState } from "./panel_state.svelte.ts";

test("a group made small stays small for each thing of that kind, and only of that kind", () => {
  const state = new PanelState();
  expect(state.isSmall("strut", "from")).toBe(false);
  state.setSmall("strut", "from", true);
  expect(state.isSmall("strut", "from")).toBe(true);
  expect(state.isSmall("foil", "from")).toBe(false);
  expect(state.isSmall("strut", "keys")).toBe(false);
  state.setSmall("strut", "from", false);
  expect(state.isSmall("strut", "from")).toBe(false);
});
