import { EditorSelection } from "@codemirror/state";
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

test("the text card is closed at the start", () => {
  const focus = new TextFocus();
  expect(focus.open).toBe(false);
  expect(focus.small).toBe(false);
  expect(focus.asked).toBe(0);
});

test("Show text asks again each time and opens a closed or a small card", () => {
  const focus = new TextFocus();
  focus.goToSelected();
  expect(focus.open).toBe(true);
  expect(focus.asked).toBe(1);
  focus.small = true;
  focus.goToSelected(); // the same selection: asked again
  expect(focus.small).toBe(false);
  expect(focus.asked).toBe(2);
});

test("a fault opens the card; it is shown until the person goes to the selected thing or the selection changes", () => {
  const focus = new TextFocus();
  focus.small = true;
  focus.showFault(fault);
  expect(focus.open).toBe(true);
  expect(focus.fault).toBe(fault);
  expect(focus.small).toBe(false);
  expect(focus.asked).toBe(1);
  focus.goToSelected();
  expect(focus.fault).toBe(null);
  focus.showFault(fault);
  focus.clearFault();
  expect(focus.fault).toBe(null);
});

test("a closed card shows no mark and no fault; it opens again at the next ask", () => {
  const focus = new TextFocus();
  focus.showFault(fault);
  focus.shown = { file: "a.yaml", line: 8 };
  focus.file = "a.yaml";
  focus.places.set("a.yaml", {
    text: "a: 1\n",
    selection: EditorSelection.single(0),
    scroll: null,
  });
  focus.close();
  expect(focus.open).toBe(false);
  expect(focus.fault).toBe(null);
  expect(focus.shown).toBe(null);
  // a close loses the open file and the place of each file: the card opens at the top file
  expect(focus.file).toBe(null);
  expect(focus.places.size).toBe(0);
  focus.goToSelected();
  expect(focus.open).toBe(true);
});

test("a line of the top file opens the card there with no fault; a fault, Show text, a new selection and a close take the line away", () => {
  const focus = new TextFocus();
  focus.small = true;
  focus.goToLine("cat.yaml", 41);
  expect(focus.open).toBe(true);
  expect(focus.small).toBe(false);
  expect(focus.line).toEqual({ file: "cat.yaml", line: 41 });
  expect(focus.fault).toBe(null);
  expect(focus.asked).toBe(1);
  focus.showFault(fault);
  expect(focus.line).toBe(null);
  focus.goToLine("cat.yaml", 41);
  expect(focus.fault).toBe(null);
  focus.goToSelected();
  expect(focus.line).toBe(null);
  focus.goToLine("cat.yaml", 41);
  focus.clearFault();
  expect(focus.line).toBe(null);
  focus.goToLine("cat.yaml", 41);
  focus.close();
  expect(focus.line).toBe(null);
});
