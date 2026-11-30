// The places of the text (design 9.3; the `places` of the `craft` message): the offset in the
// editor of a line and a column of the server, the place of the key that makes a thing, the
// things whose key holds the cursor. Pure functions. (The errors: faults.ts.)
//
// What the record shows (the MiniPOC, scripts/record_studio_session.py): the place of a key
// path is the span of its VALUE. For a block mapping (`rudder:` with its keys on the next
// lines) that span is the key word itself (`rudder`, on one line); for a scalar or a flow
// collection it is the value (`{time_constant_s: 0.05, ...}`). `end_column` is the column
// after the last character. Lines and columns count from 1; a column counts code points.
//
// The rule of `thingsAt` in a YAML file: the cursor is in the key of a thing when its line is
// one of the lines of the block of that key: from the line of the place of the key to the last
// line of a place under the key (`blockEnd`). An empty line and a comment (from a `#` that
// starts a comment to the end of the line; a line with only a comment is a comment in all of
// it) give no thing. When keys nest, the longest key wins. A file that has no place is a
// table: its things are those with a key whose text names the file (`stations:
// rudder.stations.csv` in aft.yaml names `rudder.stations.csv`). The records have no place
// in a table (no cell, no row), so the cursor in a table gives the whole part.
//
// What the cursor selects (`targetAt`) is the one rule of a selection from the text: the
// things of `thingsAt`, but a thing whose key holds the rows of a group of the tree with a
// place inside (today the values: the group `values` has one row for each value) selects that
// group, with the row under the cursor as its place inside. The page finds the group from the
// rows of the tree; it has no name of such a group.
import type {
  CraftMessage,
  Place,
  Thing,
  TreeNode,
} from "#lib/link/protocol.ts";
import { keysOfTree } from "#lib/panels/tree.ts";

type Path = readonly (string | number)[];

const same = (a: Path, b: Path) =>
  a.length === b.length && a.every((v, k) => v === b[k]);
const under = (path: Path, key: Path) =>
  path.length >= key.length && key.every((v, k) => v === path[k]);

/** The line of `offset`: its number (from 1), the offset of its start, and the offset of its
 *  end (before `\n` or `\r\n`). */
export function lineAt(
  text: string,
  offset: number,
): { line: number; start: number; end: number } {
  let line = 1;
  let start = 0;
  for (;;) {
    const next = text.indexOf("\n", start);
    if (next < 0 || next >= offset) break;
    start = next + 1;
    line += 1;
  }
  let end = text.indexOf("\n", start);
  if (end < 0) end = text.length;
  if (end > start && text[end - 1] === "\r") end -= 1;
  return { line, start, end };
}

/**
 * The UTF-16 offset in `text` of the place `line`, `column` (both from 1; a column counts
 * code points, as the server counts them). A column past the end of its line gives the end of
 * the line; a line past the last line gives the end of the text.
 */
export function offsetOf(text: string, line: number, column: number): number {
  let start = 0;
  for (let k = 1; k < line; k += 1) {
    const next = text.indexOf("\n", start);
    if (next < 0) return text.length;
    start = next + 1;
  }
  const { end } = lineAt(text, start);
  let offset = start;
  for (let k = 1; k < column && offset < end; k += 1) {
    offset += text.codePointAt(offset)! > 0xffff ? 2 : 1;
  }
  return Math.min(offset, end);
}

/** The place of the key that makes the thing `thing` (a key of `things`): the place whose
 *  path is the key of the thing, in the description of its piece. Both copies of a mirrored
 *  piece have the one place of the piece. Null when the text has no place for it. */
export function placeOf(
  thing: string,
  things: Readonly<Record<string, Thing>>,
  places: readonly Place[],
): Place | null {
  const made = things[thing];
  if (made === undefined) return null;
  return (
    places.find((p) => p.piece === made.piece && same(p.path, made.key)) ?? null
  );
}

/** The last line of the block of the key of `place`: the largest `end_line` of the places
 *  under that key, in the same file and piece. */
export function blockEnd(place: Place, places: readonly Place[]): number {
  let last = place.end_line;
  for (const p of places) {
    if (p.file === place.file && p.piece === place.piece)
      if (under(p.path, place.path)) last = Math.max(last, p.end_line);
  }
  return last;
}

/** The range `[from, to)` (UTF-16 offsets of `text`) that holds the name of the key of
 *  `place`: the span itself when it is the key word (a block mapping), else the key word on
 *  the same line before the span to the end of the span (`flap_port: {...}`). */
export function keyRange(text: string, place: Place): [number, number] {
  const from = offsetOf(text, place.line, place.column);
  const to = offsetOf(text, place.end_line, place.end_column);
  const name = String(place.path.at(-1) ?? "");
  if (text.slice(from, to).replace(/^(["'])(.*)\1$/, "$2") === name)
    return [from, to];
  const { start } = lineAt(text, from);
  const quoted = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const found = new RegExp(`(["']?)${quoted}\\1\\s*:\\s*$`).exec(
    text.slice(start, from),
  );
  return found ? [start + found.index, to] : [from, to];
}

/**
 * The final names whose key holds the cursor at `offset` of `file` (its text is `text`), by
 * the rule at the top of this file. The copies of a mirrored piece come back together, the
 * starboard copy first; else in the order of `things`.
 */
export function thingsAt(
  file: string,
  offset: number,
  text: string,
  places: readonly Place[],
  things: Readonly<Record<string, Thing>>,
): string[] {
  const own = places.filter((p) => p.file === file);
  if (own.length === 0) return ordered(tableThings(file, things), things);
  const { line, start, end } = lineAt(text, offset);
  const words = text.slice(start, end);
  if (words.trim() === "") return [];
  const comment = commentAt(words, line, start, text, own);
  if (comment >= 0) {
    if (words.slice(0, comment).trim() === "") return [];
    if (offset - start >= comment) return [];
  }
  let longest = -1;
  let found: string[] = [];
  for (const [name, thing] of Object.entries(things)) {
    const place = placeOf(name, things, places);
    if (place === null || place.file !== file) continue;
    if (line < place.line || line > blockEnd(place, places)) continue;
    if (thing.key.length > longest) {
      longest = thing.key.length;
      found = [name];
    } else if (thing.key.length === longest) found.push(name);
  }
  return ordered(found, things);
}

/** What the text selects: things, or a group with a place inside it. */
export type TextTarget =
  { things: string[]; inside: null } | { group: string; inside: string | null };

/**
 * What the cursor at `offset` of `file` selects (its text is `text`): the things of
 * `thingsAt`, but for a thing whose key holds the place of a row of `tree` with a group and a
 * place inside (the row of a value: the key path `[...key of the thing, inside]`), the group
 * of that row. Its place inside is the row whose block holds the line of the cursor; on
 * another line of the thing (its key `values:`) there is none.
 */
export function targetAt(
  file: string,
  offset: number,
  text: string,
  craft: Pick<CraftMessage, "places" | "things">,
  tree: readonly TreeNode[],
): TextTarget {
  const { places, things } = craft;
  const found = thingsAt(file, offset, text, places, things);
  const rows = keysOfTree(tree).places.filter(
    (row): row is typeof row & { group: string } =>
      row.thing === null && row.group !== null,
  );
  const { line } = lineAt(text, offset);
  for (const name of found) {
    const thing = things[name];
    const placed = rows.flatMap((row) => {
      const place = places.find(
        (p) =>
          p.file === file &&
          p.piece === thing.piece &&
          same(p.path, [...thing.key, row.inside]),
      );
      return place === undefined ? [] : [{ row, place }];
    });
    if (placed.length === 0) continue;
    const under = placed.find(
      ({ place }) => place.line <= line && line <= blockEnd(place, places),
    );
    return {
      group: (under ?? placed[0]).row.group,
      inside: under?.row.inside ?? null,
    };
  }
  return { things: found, inside: null };
}

/** The index in `words` (the text of line `line`, which starts at `start`) of the `#` that
 *  starts a comment, or -1: a `#` at the start of the line or after a space, not inside the
 *  span of a value. */
function commentAt(
  words: string,
  line: number,
  start: number,
  text: string,
  places: readonly Place[],
): number {
  const spans = places
    .filter((p) => p.line <= line && line <= p.end_line)
    .map((p) => [
      offsetOf(text, p.line, p.column) - start,
      offsetOf(text, p.end_line, p.end_column) - start,
    ]);
  for (let k = words.indexOf("#"); k >= 0; k = words.indexOf("#", k + 1)) {
    if (k > 0 && !/\s/.test(words[k - 1])) continue;
    if (spans.some(([from, to]) => from <= k && k < to)) continue;
    return k;
  }
  return -1;
}

/** The things with a key whose text names the file `file` (from the folder of the file of
 *  the thing). */
function tableThings(
  file: string,
  things: Readonly<Record<string, Thing>>,
): string[] {
  return Object.entries(things)
    .filter(([, thing]) => {
      const folder = thing.file.split("/").slice(0, -1);
      return thing.keys.some((k) => {
        if (k.text === null) return false;
        const named = k.text.replace(/^(["'])(.*)\1$/, "$2");
        return joined(folder, named) === file;
      });
    })
    .map(([name]) => name);
}

/** The path `name` from the folder `folder`, with `.` and `..` removed. */
function joined(folder: string[], name: string): string {
  const out = [...folder];
  for (const step of name.split("/")) {
    if (step === "..") out.pop();
    else if (step !== "." && step !== "") out.push(step);
  }
  return out.join("/");
}

/** `names` with the copies of one key of a piece together, the starboard copy first; the
 *  groups in the order of their first name. */
function ordered(
  names: string[],
  things: Readonly<Record<string, Thing>>,
): string[] {
  const group = (name: string) =>
    JSON.stringify([things[name].piece, things[name].key]);
  const first = new Map<string, number>();
  names.forEach((name, k) => {
    if (!first.has(group(name))) first.set(group(name), k);
  });
  const rank = (name: string) => (things[name].copy === "port" ? 1 : 0);
  return [...names].sort(
    (a, b) => first.get(group(a))! - first.get(group(b))! || rank(a) - rank(b),
  );
}
