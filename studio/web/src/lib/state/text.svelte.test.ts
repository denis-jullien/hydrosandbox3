import { expect, test } from "vitest";
import { TextFocus } from "./text.svelte.ts";

const fault = {
  error: {
    kind: "UnknownKey",
    message: "m",
    file: "a.yaml",
    line: 8,
    column: 5,
    path: ["parts"],
    group: "parts",
  },
  file: "a.yaml",
  line: 8,
  offset: 40,
};

test("Show text asks again each time and opens a small panel", () => {
  const focus = new TextFocus();
  focus.small = true;
  focus.goToSelected();
  expect(focus.small).toBe(false);
  expect(focus.asked).toBe(1);
  focus.goToSelected(); // the same selection: asked again
  expect(focus.asked).toBe(2);
});

test("a fault is shown until the person goes to the selected thing or the selection changes", () => {
  const focus = new TextFocus();
  focus.small = true;
  focus.showFault(fault);
  expect(focus.fault).toBe(fault);
  expect(focus.small).toBe(false);
  expect(focus.asked).toBe(1);
  focus.goToSelected();
  expect(focus.fault).toBe(null);
  focus.showFault(fault);
  focus.clearFault();
  expect(focus.fault).toBe(null);
});
