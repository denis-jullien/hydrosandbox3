// The look of the text panel: the colours of the YAML highlight and of the marks, from the
// variables of theme.css (their WCAG AA contrast ratios are listed there).
import { HighlightStyle } from "@codemirror/language";
import { EditorView } from "@codemirror/view";
import { tags } from "@lezer/highlight";

/** The highlight of YAML (@lezer/yaml): keys, quoted strings, comments, punctuation; a plain
 *  value has the colour of the text. */
export const highlight = HighlightStyle.define([
  { tag: tags.definition(tags.propertyName), color: "var(--code-key)" },
  {
    tag: [tags.string, tags.special(tags.string)],
    color: "var(--code-string)",
  },
  {
    tag: tags.lineComment,
    color: "var(--code-comment)",
    fontStyle: "italic",
  },
  {
    tag: [tags.separator, tags.punctuation, tags.brace, tags.squareBracket],
    color: "var(--code-punctuation)",
  },
]);

/** The sizes and colours of the editor: text of 13 px, the mark of a selected key (a
 *  background and an outline), the error line, the signs of the gutter, the selection. */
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
    outline: "2px solid var(--accent)",
    borderRadius: "2px",
  },
  ".cm-error-line": { backgroundColor: "var(--code-error-line)" },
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
