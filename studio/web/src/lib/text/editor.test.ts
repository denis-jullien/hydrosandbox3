import { afterEach, expect, test } from "vitest";
import type { SessionFile } from "#lib/link/protocol.ts";
import { TextEditor } from "./editor.ts";

const file = (path: string, text: string): SessionFile => ({
  path,
  text,
  kind: path.endsWith(".csv") ? "csv" : "yaml",
});
let editor: TextEditor | null = null;
afterEach(() => editor?.dispose());

test("a new session message replaces the state of a file only when its text changed", () => {
  editor = new TextEditor(document.createElement("div"), () => {});
  editor.setFiles([file("a.yaml", "a: 1\n"), file("t.csv", "x,y\n")]);
  expect(editor.show("a.yaml")).toBe(true);
  expect(editor.show("gone.yaml")).toBe(false);
  const before = editor.stateOf("a.yaml");
  const table = editor.stateOf("t.csv");
  editor.setFiles([file("a.yaml", "a: 1\n"), file("t.csv", "x,y\n1,2\n")]);
  expect(editor.stateOf("a.yaml")).toBe(before); // the same text: the same state
  expect(editor.stateOf("t.csv")).not.toBe(table);
  expect(editor.stateOf("t.csv")!.doc.toString()).toBe("x,y\n1,2\n");
  editor.setFiles([file("t.csv", "x,y\n1,2\n")]);
  expect(editor.stateOf("a.yaml")).toBe(undefined);
  expect(editor.file).toBe(null);
});

test("the text is read-only", () => {
  editor = new TextEditor(document.createElement("div"), () => {});
  editor.setFiles([file("a.yaml", "a: 1\n")]);
  editor.show("a.yaml");
  expect(editor.stateOf("a.yaml")!.readOnly).toBe(true);
});
