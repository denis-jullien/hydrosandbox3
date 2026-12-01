// The read-only text of the files of the session in CodeMirror 6 (design 9.4). One
// `EditorState` for each file, kept while the editor lives: a file tab keeps its cursor and its
// scroll. The text card makes the editor again at each open and for each tab of the page; the
// place of each file (its cursor and its scroll) is kept in the places of the tab of the page
// (`TextFocus.places`), so a new editor of the same tab gives them back. A close of the card
// clears them.
// `EditorState.readOnly` stops each change by the person; the view stays editable, so
// the cursor shows, moves with the keyboard, and the text can be selected and copied. The
// marks: the key of each selected thing (class `cm-selected-thing`, and the sign ▶ in the
// gutter of the lines of its block) and the line of an error (class `cm-error-line`, and the
// sign ✗ in the gutter). The colours are in look.ts.
import {
  type EditorSelection,
  EditorState,
  RangeSet,
  StateEffect,
  StateField,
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
  type DecorationSet,
} from "@codemirror/view";
import { syntaxHighlighting } from "@codemirror/language";
import { yaml } from "@codemirror/lang-yaml";
import {
  highlightSelectionMatches,
  search,
  searchKeymap,
} from "@codemirror/search";
import type { SessionFile } from "#lib/link/protocol.ts";
import { highlight, theme } from "./look.ts";

/** The key of a selected thing: `[from, to)` (UTF-16 offsets) and the lines of its block. */
export type ThingRange = {
  from: number;
  to: number;
  line: number;
  endLine: number;
};

/** The marks of the open file: the keys of the selected things, and the line of an error. */
export type Marks = { things: readonly ThingRange[]; error: number | null };

const NO_MARKS: Marks = { things: [], error: null };
const setMarks = StateEffect.define<Marks>();
const marksField = StateField.define<Marks>({
  create: () => NO_MARKS,
  update(value, transaction) {
    for (const effect of transaction.effects)
      if (effect.is(setMarks)) return effect.value;
    return value;
  },
});

const thingMark = Decoration.mark({ class: "cm-selected-thing" });
const errorLine = Decoration.line({ class: "cm-error-line" });

/** The decorations of the marks of `state`, in the order of the text. */
function decorationsOf(state: EditorState): DecorationSet {
  const { things, error } = state.field(marksField);
  const doc = state.doc;
  const ranges = things
    .filter((r) => r.from < r.to && r.to <= doc.length)
    .map((r) => thingMark.range(r.from, r.to));
  if (error !== null && error >= 1 && error <= doc.lines)
    ranges.push(errorLine.range(doc.line(error).from));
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
  "a line of the key of the selected thing",
  "cm-thing-sign",
);
const ERROR_SIGN = new SignMarker(
  "✗",
  "the line of the error",
  "cm-error-sign",
);

/** The gutter of the signs: ▶ on each line of the block of a selected key, ✗ on an error. */
const signs = gutter({
  class: "cm-sign-gutter",
  markers(view) {
    const { things, error } = view.state.field(marksField);
    const doc = view.state.doc;
    const lines = new Map<number, SignMarker>();
    for (const r of things)
      for (let k = r.line; k <= Math.min(r.endLine, doc.lines); k += 1)
        lines.set(k, THING_SIGN);
    if (error !== null && error >= 1 && error <= doc.lines)
      lines.set(error, ERROR_SIGN);
    const sorted = [...lines].sort(([a], [b]) => a - b);
    return RangeSet.of(sorted.map(([k, sign]) => sign.range(doc.line(k).from)));
  },
  lineMarkerChange: (update) =>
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

/** The extensions of each file: `yaml` for a `.yaml` or `.yml` file. */
function extensionsOf(path: string, listen: Extension): Extension[] {
  const base = [
    EditorState.readOnly.of(true),
    lineNumbers(),
    drawSelection(),
    signs,
    marksField,
    EditorView.decorations.compute([marksField], decorationsOf),
    search({ top: true }),
    EditorState.phrases.of({ close: "Close" }),
    closeWord,
    highlightSelectionMatches(),
    keymap.of(searchKeymap),
    syntaxHighlighting(highlight),
    theme,
    listen,
  ];
  return /\.ya?ml$/i.test(path) ? [...base, yaml()] : base;
}

type Held = {
  text: string;
  state: EditorState;
  scroll: StateEffect<unknown> | null;
};

/** The place of the person in a file: the cursor and the scroll, for the text `text` (a new text
 *  of the file drops it). */
export type FilePlace = {
  text: string;
  selection: EditorSelection;
  scroll: StateEffect<unknown> | null;
};

/**
 * The editor of the text panel. `oncursor(offset)` is called when the person puts the cursor:
 * a move by the keyboard, and the end of a press of the pointer (a drag that selects text for
 * a copy does not call it before the pointer is up). `places`: the places of the tab of the
 * page; the editor reads them for each new state, and writes the place of the open file at each
 * move of its cursor and each scroll (when the card goes, its view is out of the page already:
 * its scroll can not be read then).
 */
export class TextEditor {
  private readonly view: EditorView;
  private readonly held = new Map<string, Held>();
  private readonly listen: Extension;
  private open: string | null = null;
  private pressed = false;

  constructor(
    parent: HTMLElement,
    private readonly oncursor: (offset: number) => void,
    private readonly places: Map<string, FilePlace>,
  ) {
    this.listen = EditorView.updateListener.of((update) => {
      if (update.selectionSet) this.keep();
      if (this.pressed || !update.selectionSet) return;
      if (update.transactions.some((t) => t.isUserEvent("select")))
        this.oncursor(update.state.selection.main.head);
    });
    this.view = new EditorView({ parent });
    this.view.scrollDOM.addEventListener("scroll", this.scrolled, {
      passive: true,
    });
    this.view.dom.addEventListener("pointerdown", this.down);
    window.addEventListener("pointerup", this.up);
    window.addEventListener("pointercancel", this.cancel);
    window.addEventListener("blur", this.cancel);
  }

  /** The path of the open file, or null. */
  get file(): string | null {
    return this.open;
  }

  /** The kept state of the file `path` (its text and its cursor), or undefined. The state of
   *  the open file is that of the view. */
  stateOf(path: string): EditorState | undefined {
    return path === this.open ? this.view.state : this.held.get(path)?.state;
  }

  /** Take the files of a session: a state for a new file or a new text; a file with the same
   *  text keeps its state (its cursor and its scroll). A new state takes the kept place of its
   *  file when the text is the same; else the place goes. */
  setFiles(files: readonly SessionFile[]): void {
    const paths = new Set(files.map((f) => f.path));
    for (const path of [...this.held.keys()])
      if (!paths.has(path)) this.held.delete(path);
    for (const path of [...this.places.keys()])
      if (!paths.has(path)) this.places.delete(path);
    for (const { path, text } of files) {
      if (this.held.get(path)?.text === text) continue;
      let place = this.places.get(path);
      if (place !== undefined && place.text !== text) {
        this.places.delete(path);
        place = undefined;
      }
      const extensions = extensionsOf(path, this.listen);
      const state = EditorState.create({
        doc: text,
        extensions,
        selection: place?.selection,
      });
      this.held.set(path, { text, state, scroll: place?.scroll ?? null });
      if (path === this.open) this.view.setState(state);
    }
    if (this.open !== null && !paths.has(this.open)) this.open = null;
  }

  /** Show the file `path` with its cursor and its scroll. False when the session has no such
   *  file. */
  show(path: string): boolean {
    const next = this.held.get(path);
    if (next === undefined) return false;
    if (path === this.open) return true;
    this.keep();
    this.open = path;
    this.view.setState(next.state);
    if (next.scroll) this.view.dispatch({ effects: next.scroll });
    return true;
  }

  /** Set the marks of the open file. */
  mark(marks: Marks): void {
    this.view.dispatch({ effects: setMarks.of(marks) });
  }

  /** Scroll so that `offset` of the open file is at the middle of the view. */
  scrollTo(offset: number): void {
    const at = Math.min(Math.max(0, offset), this.view.state.doc.length);
    this.view.dispatch({
      effects: EditorView.scrollIntoView(at, { y: "center" }),
    });
  }

  /** Measure again (the panel opened or changed its size). */
  measure(): void {
    this.view.requestMeasure();
  }

  dispose(): void {
    this.view.scrollDOM.removeEventListener("scroll", this.scrolled);
    this.view.dom.removeEventListener("pointerdown", this.down);
    window.removeEventListener("pointerup", this.up);
    window.removeEventListener("pointercancel", this.cancel);
    window.removeEventListener("blur", this.cancel);
    this.view.destroy();
  }

  /** Keep the state and the scroll of the open file, also in the places of the tab. */
  private keep(): void {
    if (this.open === null) return;
    const held = this.held.get(this.open);
    if (held === undefined) return;
    held.state = this.view.state;
    held.scroll = this.view.scrollSnapshot();
    this.places.set(this.open, {
      text: held.text,
      selection: held.state.selection,
      scroll: held.scroll,
    });
  }

  private readonly scrolled = () => this.keep();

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
    setTimeout(() => this.oncursor(this.view.state.selection.main.head), 0);
  };

  /** The press ends with no pointer up here (a cancel, or the window lost the focus). */
  private readonly cancel = () => {
    this.pressed = false;
  };
}
