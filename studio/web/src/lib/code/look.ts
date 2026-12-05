// The look of the code card: the colours of the Python highlight and of the marks, from the
// variables of theme.css (their WCAG AA contrast ratios are listed there).
import { HighlightStyle } from "@codemirror/language";
import { EditorView } from "@codemirror/view";
import { tags } from "@lezer/highlight";

/** The highlight of Python (@lezer/python): keywords, strings, comments, operators and
 *  punctuation. A name and a number have the colour of the text. */
export const highlight = HighlightStyle.define([
  // each kind of keyword (def, return, import, for, in, True, None, self) is a keyword
  {
    tag: [tags.keyword, tags.bool, tags.null, tags.self],
    color: "var(--code-key)",
  },
  {
    tag: [tags.string, tags.special(tags.string)],
    color: "var(--code-string)",
  },
  {
    tag: tags.comment,
    color: "var(--code-comment)",
    fontStyle: "italic",
  },
  {
    tag: [
      tags.operator,
      tags.punctuation,
      tags.paren,
      tags.brace,
      tags.squareBracket,
    ],
    color: "var(--code-punctuation)",
  },
]);

/** The line of the outline of the mark of a selected thing, at each side of a line. */
const LEFT = "inset 2px 0 var(--accent)";
const RIGHT = "inset -2px 0 var(--accent)";
const TOP = "inset 0 2px var(--accent)";
const BOTTOM = "inset 0 -2px var(--accent)";

/** The sizes and colours of the editor: text of 13 px, the mark of the lines of the call of a
 *  selected thing (a background and one outline around all its lines), the error line and its
 *  words, the signs of the gutter, the selection of text. */
export const theme = EditorView.theme({
  "&": {
    height: "100%",
    fontSize: "var(--code-font-size)",
    color: "var(--panel-text)",
    backgroundColor: "var(--panel-background)",
  },
  ".cm-scroller": { fontFamily: "var(--code-font)", lineHeight: "1.5" },
  ".cm-gutters": {
    backgroundColor: "var(--code-gutter)",
    color: "var(--panel-muted)",
    borderRight: "1px solid var(--panel-border)",
  },
  ".cm-selected-thing": {
    backgroundColor: "var(--code-mark)",
    boxShadow: `${LEFT}, ${RIGHT}`,
  },
  ".cm-selected-thing.cm-thing-start": {
    boxShadow: `${LEFT}, ${RIGHT}, ${TOP}`,
    borderTopLeftRadius: "2px",
    borderTopRightRadius: "2px",
  },
  ".cm-selected-thing.cm-thing-end": {
    boxShadow: `${LEFT}, ${RIGHT}, ${BOTTOM}`,
    borderBottomLeftRadius: "2px",
    borderBottomRightRadius: "2px",
  },
  ".cm-selected-thing.cm-thing-start.cm-thing-end": {
    boxShadow: `${LEFT}, ${RIGHT}, ${TOP}, ${BOTTOM}`,
  },
  ".cm-error-line": { backgroundColor: "var(--code-error-line)" },
  // the words of the error, below its line: the colour of a fault, as the text of the band.
  // They stay in the visible part of the text when it scrolls to the side: at the right of the
  // gutters and as wide as the visible width (code/editor.ts measures the two widths)
  ".cm-error-words": {
    position: "sticky",
    left: "var(--code-gutters, 0px)",
    boxSizing: "border-box",
    width: "calc(var(--code-visible, 100%) - var(--code-gutters, 0px))",
    padding: "2px 6px 4px 16px",
    backgroundColor: "var(--code-error-line)",
    color: "var(--fault-text)",
    fontFamily: "var(--font)",
    fontSize: "var(--font-size-small)",
    whiteSpace: "pre-wrap",
    overflowWrap: "anywhere",
  },
  ".cm-thing-sign": { color: "var(--accent)" },
  ".cm-error-sign": { color: "var(--fault-text)", fontWeight: "700" },
  ".cm-sign-gutter .cm-gutterElement": { padding: "0 4px", minWidth: "1em" },
  // the same selectors as the base theme of CodeMirror, so that this colour wins
  "&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground":
    { backgroundColor: "var(--chosen-background)" },
  ".cm-cursor": { borderLeftColor: "var(--panel-text)" },
  ".cm-panels": { fontSize: "var(--font-size-small)" },
  // the search panel: CodeMirror gives its buttons and fields 70 % and its labels 80 % (with
  // selectors of three classes); these selectors have four, so they win
  ".cm-panels .cm-panel.cm-search .cm-button, .cm-panels .cm-panel.cm-search .cm-textfield, .cm-panels .cm-panel.cm-search label":
    { fontSize: "var(--font-size-small)" },
});
