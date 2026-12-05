// The read-only text of the craft file in CodeMirror 6, with the colours of Python. A long line
// wraps.
// `EditorState.readOnly` stops each change by the person; the view stays editable, so the
// cursor shows, moves with the keyboard, and the text can be selected, searched and copied.
// The marks: each line of a selected thing (class `cm-selected-thing`, and the sign ▶ in the
// gutter) and the line of an error (class `cm-error-line`, the sign ✗ in the gutter, and the
// words of the error below the line). The colours are in look.ts.
import { python } from "@codemirror/lang-python";
import { syntaxHighlighting } from "@codemirror/language";
import {
  highlightSelectionMatches,
  search,
  searchKeymap,
} from "@codemirror/search";
import {
  EditorState,
  RangeSet,
  StateEffect,
  StateField,
  type ChangeSpec,
  type Extension,
} from "@codemirror/state";
import {
  Decoration,
  drawSelection,
  EditorView,
  gutter,
  GutterMarker,
  keymap,
  lineNumbers,
  WidgetType,
  type DecorationSet,
} from "@codemirror/view";
import type { CodeMessage } from "#lib/link/protocol.ts";
import { highlight, theme } from "./look.ts";

/** The marks of the text: the lines of the selected things (from 1), and the line of an error
 *  with its words. */
export type Marks = {
  lines: readonly number[];
  error: { line: number; words: string } | null;
};

const NO_MARKS: Marks = { lines: [], error: null };
const setMarks = StateEffect.define<Marks>();
const marksField = StateField.define<Marks>({
  create: () => NO_MARKS,
  update(value, transaction) {
    for (const effect of transaction.effects)
      if (effect.is(setMarks)) return effect.value;
    return value;
  },
});

/** The lines of `marks` that the text has: the lines of the things (each one time, in order)
 *  and the error line, or null. */
function linesIn(state: EditorState): {
  things: number[];
  error: Marks["error"];
} {
  const { lines, error } = state.field(marksField);
  const count = state.doc.lines;
  const has = (line: number) =>
    Number.isInteger(line) && line >= 1 && line <= count;
  return {
    things: [...new Set(lines.filter(has))].sort((a, b) => a - b),
    error: error !== null && has(error.line) ? error : null,
  };
}

/** The words of an error, as a block below its line. */
class ErrorWords extends WidgetType {
  constructor(private readonly words: string) {
    super();
  }
  override eq(other: WidgetType): boolean {
    return other instanceof ErrorWords && other.words === this.words;
  }
  override toDOM(): HTMLElement {
    const element = document.createElement("div");
    element.className = "cm-error-words";
    element.setAttribute("role", "status");
    element.textContent = this.words;
    return element;
  }
}

const thingLine = Decoration.line({ class: "cm-selected-thing" });
const errorLine = Decoration.line({ class: "cm-error-line" });

/** The decorations of the marks of `state`, in the order of the text. A block widget must come
 *  from the state (not from a plugin of the view): this is a function of a state field. */
function decorationsOf(state: EditorState): DecorationSet {
  const { things, error } = linesIn(state);
  const doc = state.doc;
  const ranges = things.map((k) => thingLine.range(doc.line(k).from));
  if (error !== null) {
    const line = doc.line(error.line);
    ranges.push(errorLine.range(line.from));
    const words = Decoration.widget({
      widget: new ErrorWords(error.words),
      block: true,
      side: 1,
    });
    ranges.push(words.range(line.to));
  }
  return Decoration.set(ranges, true);
}

class SignMarker extends GutterMarker {
  constructor(
    private readonly sign: string,
    private readonly words: string,
    readonly elementClass: string,
  ) {
    super();
  }
  override eq(other: GutterMarker): boolean {
    return other instanceof SignMarker && other.sign === this.sign;
  }
  override toDOM(): Node {
    const element = document.createElement("span");
    element.textContent = this.sign;
    element.title = this.words;
    return element;
  }
}
const THING_SIGN = new SignMarker(
  "▶",
  "a line of the selected thing",
  "cm-thing-sign",
);
const ERROR_SIGN = new SignMarker(
  "✗",
  "the line of the error",
  "cm-error-sign",
);

/** The gutter of the signs: ▶ on each line of a selected thing, ✗ on the error line. */
const signs = gutter({
  class: "cm-sign-gutter",
  markers(view) {
    const { things, error } = linesIn(view.state);
    const doc = view.state.doc;
    const lines = new Map<number, SignMarker>();
    for (const k of things) lines.set(k, THING_SIGN);
    if (error !== null) lines.set(error.line, ERROR_SIGN);
    const sorted = [...lines].sort(([a], [b]) => a - b);
    return RangeSet.of(sorted.map(([k, sign]) => sign.range(doc.line(k).from)));
  },
  lineMarkerChange: (update) =>
    update.docChanged ||
    update.transactions.some((t) => t.effects.some((e) => e.is(setMarks))),
  initialSpacer: () => THING_SIGN,
});

/** The close button of the search panel of CodeMirror is the icon `×` only: it gets the word
 *  `Close` (each button has a text label). The panel does not draw that button again. */
const closeWord = EditorView.updateListener.of((update) => {
  const close = update.view.dom.querySelector<HTMLElement>(
    '.cm-search button[name="close"]',
  );
  if (close && close.textContent !== "Close") close.textContent = "Close";
});

/** The change from the text `old` to the text `next`: the part between their common start and
 *  their common end. The cursor and the scroll stay at the same words. */
function changeOf(old: string, next: string): ChangeSpec {
  const least = Math.min(old.length, next.length);
  let start = 0;
  while (start < least && old[start] === next[start]) start += 1;
  let end = 0;
  while (
    end < least - start &&
    old[old.length - 1 - end] === next[next.length - 1 - end]
  )
    end += 1;
  return {
    from: start,
    to: old.length - end,
    insert: next.slice(start, next.length - end),
  };
}

/**
 * The editor of the code card. `oncursor(line)` is called when the person puts the cursor: a
 * move by the keyboard, and the end of a press of the pointer (a drag that selects text for a
 * copy does not call it before the pointer is up). A move of the cursor by the page, a new
 * text and a scroll do not call it.
 */
export class CodeEditor {
  private readonly view: EditorView;
  /** The digest of the text shown, or null before the first text. */
  private digest: string | null = null;
  private pressed = false;

  constructor(
    parent: HTMLElement,
    private readonly oncursor: (line: number) => void,
  ) {
    const listen = EditorView.updateListener.of((update) => {
      if (this.pressed || !update.selectionSet) return;
      if (update.transactions.some((t) => t.isUserEvent("select")))
        this.cursor(update.state);
    });
    const extensions: Extension[] = [
      EditorState.readOnly.of(true),
      // a line of Python is often wider than the card: it wraps, so that the whole line and
      // the whole words of an error below it show with no side scroll
      EditorView.lineWrapping,
      lineNumbers(),
      drawSelection(),
      signs,
      marksField,
      // "doc": a new text gives the marks again (a line can be out of the new text)
      EditorView.decorations.compute(["doc", marksField], decorationsOf),
      search({ top: true }),
      EditorState.phrases.of({ close: "Close" }),
      closeWord,
      highlightSelectionMatches(),
      keymap.of(searchKeymap),
      python(),
      syntaxHighlighting(highlight),
      theme,
      listen,
    ];
    this.view = new EditorView({
      parent,
      state: EditorState.create({ extensions }),
    });
    this.view.dom.addEventListener("pointerdown", this.down);
    window.addEventListener("pointerup", this.up);
    window.addEventListener("pointercancel", this.cancel);
    window.addEventListener("blur", this.cancel);
  }

  /** Show the text of `code`. The same digest keeps the state (the cursor and the scroll); a
   *  new text is a change of the words that differ, so the cursor, the scroll and the marks
   *  stay. */
  setCode(code: CodeMessage): void {
    if (code.digest === this.digest) return;
    this.digest = code.digest;
    const old = this.view.state.doc.toString();
    if (old !== code.text)
      this.view.dispatch({ changes: changeOf(old, code.text) });
  }

  /** Set the marks of the text. */
  mark(marks: Marks): void {
    this.view.dispatch({ effects: setMarks.of(marks) });
  }

  /** Scroll so that the line `line` (from 1) is at the middle of the view. A line out of the
   *  text does nothing. */
  scrollToLine(line: number): void {
    const doc = this.view.state.doc;
    if (line < 1 || line > doc.lines) return;
    this.view.dispatch({
      effects: EditorView.scrollIntoView(doc.line(line).from, { y: "center" }),
    });
  }

  /** Measure again (the card opened again or changed its size). */
  measure(): void {
    this.view.requestMeasure();
  }

  dispose(): void {
    this.view.dom.removeEventListener("pointerdown", this.down);
    window.removeEventListener("pointerup", this.up);
    window.removeEventListener("pointercancel", this.cancel);
    window.removeEventListener("blur", this.cancel);
    this.view.destroy();
  }

  private cursor(state: EditorState): void {
    this.oncursor(state.doc.lineAt(state.selection.main.head).number);
  }

  /** A press on the text itself: not on the gutters (line numbers, signs), the scroll bar or
   *  the search panel, which do not move the cursor. */
  private readonly down = (event: PointerEvent) => {
    const target = event.target as Node | null;
    const onText = target !== null && this.view.contentDOM.contains(target);
    if (event.isPrimary && event.button === 0 && onText) this.pressed = true;
  };

  private readonly up = () => {
    if (!this.pressed) return;
    this.pressed = false;
    // CodeMirror sets the last selection of the press on its own mouseup: read it after that
    setTimeout(() => this.cursor(this.view.state), 0);
  };

  /** The press ends with no pointer up here (a cancel, or the window lost the focus). */
  private readonly cancel = () => {
    this.pressed = false;
  };
}
