import { afterEach, expect, test } from "vitest";
import { language } from "@codemirror/language";
import { findNext, setSearchQuery, SearchQuery } from "@codemirror/search";
import { EditorView } from "@codemirror/view";
import type { CodeMessage } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { CodeEditor } from "./editor.ts";

const code = recordedOf("small", "code", 1);
let editor: CodeEditor | null = null;
let host: HTMLElement | null = null;
afterEach(() => {
  editor?.dispose();
  editor = null;
  host?.remove();
  host = null;
});

/** An editor of `text` in a host in the document, and the lines that the person put the
 *  cursor on. */
function made(text: CodeMessage = code) {
  host = document.createElement("div");
  document.body.append(host);
  /** The lines that each cursor of the person gave (code/calls.ts `linesAround`). */
  const lines: number[][] = [];
  editor = new CodeEditor(host, (around) => lines.push(around));
  editor.setCode(text);
  const view = EditorView.findFromDOM(
    host.querySelector<HTMLElement>(".cm-editor")!,
  )!;
  return { editor, view, lines };
}

/** Wait for the next frame of the page and the measure of the editor. */
const frame = () => new Promise((done) => setTimeout(done, 40));

/** The line element of the line `line` (from 1). */
function lineElement(view: EditorView, line: number): HTMLElement {
  const { node } = view.domAtPos(view.state.doc.line(line).from);
  const element = node instanceof HTMLElement ? node : node.parentElement!;
  return element.closest(".cm-line") as HTMLElement;
}

/** A key that the person presses in the text. */
const press = (view: EditorView, key: string, ctrlKey = false) =>
  view.contentDOM.dispatchEvent(
    new KeyboardEvent("keydown", { key, ctrlKey, bubbles: true }),
  );

/** A move of the cursor to `pos` as the view gives it for a key of the person. */
const moved = (view: EditorView, pos: number) =>
  view.dispatch({ selection: { anchor: pos }, userEvent: "select" });

/** The signs `sign` of the gutter (not the hidden spacer that gives the gutter its width). */
const signsOf = (view: EditorView, sign: string) =>
  [...view.dom.querySelectorAll<HTMLElement>(`.cm-gutterElement.${sign}`)]
    .filter((element) => element.style.visibility !== "hidden")
    .map((element) => element.textContent);

test("the text cannot be changed: a change in the text of the page is undone; the cursor moves and gives its line", async () => {
  const { view, lines } = made();
  expect(view.state.readOnly).toBe(true);
  expect(view.contentDOM.getAttribute("aria-readonly")).toBe("true");
  // a key typed in the text changes the text of the page: the editor reads it back
  const first = lineElement(view, 5);
  const words = document.createTreeWalker(first, NodeFilter.SHOW_TEXT);
  const node = words.nextNode() as Text;
  node.data = `x${node.data}`;
  await frame();
  expect(view.state.doc.toString()).toBe(code.text);
  // a move of the cursor by an arrow key of the person gives the line of the cursor
  press(view, "ArrowDown");
  moved(view, view.state.doc.line(16).from + 4);
  expect(view.state.selection.main.head).toBe(view.state.doc.line(16).from + 4);
  expect(lines).toEqual([[16]]);
  // a move of the cursor by the page gives nothing
  view.dispatch({ selection: { anchor: view.state.doc.line(18).from } });
  expect(lines).toEqual([[16]]);
});

test("a line inside a call gives the first line of each call around it: the cursor on any line of a call finds its thing", () => {
  const { view, lines } = made();
  press(view, "ArrowDown");
  moved(view, view.state.doc.line(23).from); // flaps=(flap,), on=rake)
  expect(lines).toEqual([[23, 18]]);
});

test("Ctrl A, a search and a press on the words of the error give no cursor; an arrow key and a press on the text do", async () => {
  const { editor, view, lines } = made();
  press(view, "a", true);
  view.dispatch({
    selection: { anchor: 0, head: view.state.doc.length },
    userEvent: "select",
  });
  view.dispatch({
    effects: setSearchQuery.of(new SearchQuery({ search: "rake" })),
  });
  press(view, "Enter");
  expect(findNext(view)).toBe(true);
  expect(view.state.selection.main.empty).toBe(false); // the search selected a match
  editor.mark({ lines: [], error: { line: 16, words: "axis has 2 items" } });
  await frame();
  const words = view.dom.querySelector<HTMLElement>(".cm-error-words")!;
  words.dispatchEvent(
    new PointerEvent("pointerdown", {
      bubbles: true,
      isPrimary: true,
      button: 0,
    }),
  );
  window.dispatchEvent(new PointerEvent("pointerup"));
  await frame();
  expect(lines).toEqual([]);
  press(view, "ArrowUp");
  moved(view, view.state.doc.line(17).from);
  lineElement(view, 18).dispatchEvent(
    new PointerEvent("pointerdown", {
      bubbles: true,
      isPrimary: true,
      button: 0,
    }),
  );
  window.dispatchEvent(new PointerEvent("pointerup"));
  await frame();
  expect(lines).toEqual([[17], [17]]);
});

test("the Python mode is in the state", () => {
  const { view } = made();
  expect(view.state.facet(language)?.name).toBe("python");
});

test("the error line has the class cm-error-line, the sign ✗ in the gutter and its words below it", async () => {
  const { editor, view } = made();
  editor.mark({ lines: [], error: { line: 16, words: "axis has 2 items" } });
  await frame();
  expect(lineElement(view, 16).classList.contains("cm-error-line")).toBe(true);
  expect(lineElement(view, 15).classList.contains("cm-error-line")).toBe(false);
  expect(signsOf(view, "cm-error-sign")).toEqual(["✗"]);
  const words = view.dom.querySelector(".cm-error-words");
  expect(words?.textContent).toBe("axis has 2 items");
  // the words are between the error line and the next line
  expect(lineElement(view, 16).nextElementSibling).toBe(words);
  // no error: no mark
  editor.mark({ lines: [], error: null });
  await frame();
  expect(view.dom.querySelectorAll(".cm-error-line")).toHaveLength(0);
  expect(signsOf(view, "cm-error-sign")).toEqual([]);
  expect(view.dom.querySelector(".cm-error-words")).toBeNull();
});

test("each line of the call of a selected thing has the class cm-selected-thing; its first line has the sign ▶", async () => {
  const { editor, view } = made();
  editor.mark({ lines: [18, 24, 18], error: null });
  await frame();
  const marked = [...view.dom.querySelectorAll(".cm-selected-thing")];
  // wing: lines 18 to 23; strut: lines 24 to 26
  const calls = [18, 19, 20, 21, 22, 23, 24, 25, 26];
  expect(marked).toEqual(calls.map((line) => lineElement(view, line)));
  const ends = (name: string) =>
    [...view.dom.querySelectorAll(`.${name}`)].map((element) =>
      marked.indexOf(element),
    );
  expect(ends("cm-thing-start")).toEqual([0, 6]);
  expect(ends("cm-thing-end")).toEqual([5, 8]);
  expect(signsOf(view, "cm-thing-sign")).toEqual(["▶", "▶"]);
  // a line out of the text has no mark
  editor.mark({ lines: [999], error: null });
  await frame();
  expect(view.dom.querySelectorAll(".cm-selected-thing")).toHaveLength(0);
});

test("a new code message with the same digest keeps the state (the cursor and the scroll); a new digest keeps the marks", () => {
  const { editor, view } = made();
  editor.mark({ lines: [16], error: null });
  view.dispatch({ selection: { anchor: 120 } });
  const before = view.state;
  editor.setCode({ ...code });
  expect(view.state).toBe(before);
  const next = recordedOf("small", "code", 2);
  expect(next.digest).not.toBe(code.digest);
  editor.setCode(next);
  expect(view.state.doc.toString()).toBe(next.text);
  expect(view.state.facet(language)?.name).toBe("python");
  expect(view.dom.querySelectorAll(".cm-selected-thing")).toHaveLength(1);
});

test("a new text is the change of the words that differ: the cursor stays on the same words", () => {
  const { editor, view } = made();
  const at = view.state.doc.line(16).from + 9; // in `hs.Joint(` of the line of rake
  view.dispatch({ selection: { anchor: at } });
  const words = view.state.sliceDoc(at, at + 8);
  const added = "# a new line\n";
  editor.setCode({ ...code, digest: "another", text: added + code.text });
  const head = view.state.selection.main.head;
  expect(head).toBe(at + added.length);
  expect(view.state.sliceDoc(head, head + 8)).toBe(words);
  expect(view.state.doc.lineAt(head).number).toBe(17);
});
