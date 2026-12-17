// The keys of the block Tree as data (the WAI-ARIA tree pattern): which row has the focus
// after a key, which row opens or closes, which row is selected. The function is pure;
// Tree.svelte applies its result.
import type { Mark } from "#lib/link/protocol.ts";

/** A row of the block Tree. */
export type Row = {
  id: string;
  label: string;
  /** A name of Icon.svelte. */
  icon: string;
  mark: Mark | null;
  /** The words of the hover text after the label: the word of the mark, the note. */
  hover: string | null;
  /** A section: its name in capitals with a chevron; it opens and closes, it is not selected. */
  header: boolean;
  /** The eye of a row of SOURCES: true (it shows its things in the view), false (it hides
   *  them), or null: the row has no eye. */
  eye: boolean | null;
  /** True for a file that a part is built from: the row has the mark ▣. */
  built: boolean;
  /** A short quiet text after the name (a state word, a count), or none. Its words are also in
   *  the hover text: a screen reader does not read it two times. */
  after?: string | null;
  children: Row[];
};

/** What a key does: the row that has the focus after it, a row to open or close, a row to
 *  select, the eye of a row to set, a row whose file to open (in its tab). Each field is null
 *  when the key does not change it. */
export type Move = {
  focus: string | null;
  toggle: { id: string; open: boolean } | null;
  select: string | null;
  eye: { id: string; on: boolean } | null;
  open: string | null;
};

/** The keys of a row with an eye (a row of SOURCES), as `aria-keyshortcuts` gives them: V shows
 *  or hides its things in the view, O opens the tab of its file. */
export const EYE_KEYS = "V O";

/** A row that shows, with the row above it in the tree (null for a row of the first level). */
type Shown = { row: Row; parent: string | null };

/** The rows that show, from the top down: each row, then its children when it is open. */
function shownOf(
  rows: readonly Row[],
  open: ReadonlySet<string>,
  parent: string | null = null,
): Shown[] {
  return rows.flatMap((row) => [
    { row, parent },
    ...(open.has(row.id) ? shownOf(row.children, open, row.id) : []),
  ]);
}

/** The ids of the rows that show, from the top down. */
export function shownIds(
  rows: readonly Row[],
  open: ReadonlySet<string>,
): string[] {
  return shownOf(rows, open).map(({ row }) => row.id);
}

/**
 * What the key `key` does when the row `focus` has the focus. `ArrowDown` and `ArrowUp` go
 * through the rows that show. `ArrowRight` opens a closed row, else goes to its first child.
 * `ArrowLeft` closes an open row, else goes to its parent. `Home` and `End` go to the first
 * and the last row that shows. `Enter` and the space key select the row; on a header they
 * open or close it. On a row with an eye, `v` sets the eye to the other state and `o` opens
 * the file of the row (as a double click; the letters in either case). A held key repeats
 * (`repeat` is true): a repeat of `v` or `o` keeps the focus and does nothing, so a held key
 * does its action one time; the other keys repeat. A key of this list always gives a focus
 * (the same row when it does not move). A key that is not in the list gives a move with all
 * fields null. A focus that is not a row that shows counts as none: `ArrowDown` and `Home`
 * then go to the first row, `ArrowUp` and `End` to the last, and the other keys do nothing.
 */
export function moveOf(
  rows: Row[],
  open: ReadonlySet<string>,
  focus: string | null,
  key: string,
  repeat = false,
): Move {
  const none: Move = {
    focus: null,
    toggle: null,
    select: null,
    eye: null,
    open: null,
  };
  const shown = shownOf(rows, open);
  if (shown.length === 0) return none;
  const first = shown[0].row.id;
  const last = shown[shown.length - 1].row.id;
  const k = shown.findIndex(({ row }) => row.id === focus);
  if (k < 0) {
    if (key === "ArrowDown" || key === "Home") return { ...none, focus: first };
    if (key === "ArrowUp" || key === "End") return { ...none, focus: last };
    return none;
  }
  const { row, parent } = shown[k];
  const stay: Move = { ...none, focus: row.id };
  const isOpen = row.children.length > 0 && open.has(row.id);
  const toggle = { id: row.id, open: !isOpen };
  switch (key) {
    case "ArrowDown":
      return {
        ...none,
        focus: shown[Math.min(k + 1, shown.length - 1)].row.id,
      };
    case "ArrowUp":
      return { ...none, focus: shown[Math.max(k - 1, 0)].row.id };
    case "Home":
      return { ...none, focus: first };
    case "End":
      return { ...none, focus: last };
    case "ArrowRight":
      if (row.children.length === 0) return stay;
      return isOpen
        ? { ...none, focus: row.children[0].id }
        : { ...stay, toggle };
    case "ArrowLeft":
      if (isOpen) return { ...stay, toggle };
      return parent === null ? stay : { ...none, focus: parent };
    case "Enter":
    case " ":
      if (!row.header) return { ...stay, select: row.id };
      return row.children.length === 0 ? stay : { ...stay, toggle };
  }
  if (row.eye === null) return none;
  switch (key.toLowerCase()) {
    case "v":
      return repeat ? stay : { ...stay, eye: { id: row.id, on: !row.eye } };
    case "o":
      return repeat ? stay : { ...stay, open: row.id };
    default:
      return none;
  }
}
