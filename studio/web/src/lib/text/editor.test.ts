import { afterEach, expect, test } from "vitest";
import { EditorView } from "@codemirror/view";
import type { SessionFile } from "#lib/link/protocol.ts";
import { TextEditor, type FilePlace } from "./editor.ts";

const file = (path: string, text: string): SessionFile => ({
  path,
  text,
  kind: path.endsWith(".csv") ? "csv" : "yaml",
});
let editor: TextEditor | null = null;
afterEach(() => editor?.dispose());

test("a new session message replaces the state of a file only when its text changed", () => {
  editor = new TextEditor(document.createElement("div"), () => {}, new Map());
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
  editor = new TextEditor(document.createElement("div"), () => {}, new Map());
  editor.setFiles([file("a.yaml", "a: 1\n")]);
  editor.show("a.yaml");
  expect(editor.stateOf("a.yaml")!.readOnly).toBe(true);
});

test("a new editor with the places of a tab gives back the cursor of each file whose text did not change", () => {
  const places = new Map<string, FilePlace>();
  const host = document.createElement("div");
  editor = new TextEditor(host, () => {}, places);
  editor.setFiles([file("a.yaml", "a: 1\nb: 2\n"), file("b.yaml", "c: 3\n")]);
  editor.show("a.yaml");
  const view = EditorView.findFromDOM(
    host.querySelector<HTMLElement>(".cm-editor")!,
  )!;
  view.dispatch({ selection: { anchor: 7 } });
  editor.show("b.yaml"); // a.yaml is left: its place is kept
  view.dispatch({ selection: { anchor: 2 } }); // the place of the open file is kept at once
  editor.dispose(); // the card goes with b.yaml open (a change of tab)
  expect([...places.keys()].sort()).toEqual(["a.yaml", "b.yaml"]);
  // the card of the same tab is made again: the same texts keep their cursor
  editor = new TextEditor(document.createElement("div"), () => {}, places);
  editor.setFiles([file("a.yaml", "a: 1\nb: 2\n"), file("b.yaml", "c: 4\n")]);
  expect(editor.stateOf("a.yaml")!.selection.main.head).toBe(7);
  // a new text of a file drops its place
  expect(editor.stateOf("b.yaml")!.selection.main.head).toBe(0);
  expect(places.has("b.yaml")).toBe(false);
});
