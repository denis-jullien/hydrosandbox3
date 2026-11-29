// What the text panel shows (design 9.4): the tabs of the files of the session, and the marks
// of the selected things in the text. Pure functions; TextPanel.svelte shows their result.
import type { Place, SessionFile, Thing } from "#lib/link/protocol.ts";
import { blockEnd, keyRange, placeOf } from "./places.ts";

/** A tab: the path of its file (`id`), the file name (`label`) and the path (`title`). */
export type FileTab = { id: string; label: string; title: string };

/** The mark of the key of a selected thing: its file, `[from, to)` in the text of the file
 *  (UTF-16 offsets; it holds the name of the key) and the lines of the block of the key. */
export type KeyMark = {
  file: string;
  from: number;
  to: number;
  line: number;
  endLine: number;
};

/** One tab for each file: the top file first, then in the order of `files`. The label is the
 *  file name; when two files have one name, the label is the path. */
export function tabsOf(
  files: readonly SessionFile[],
  top: string | null,
): FileTab[] {
  const ordered = [
    ...files.filter((f) => f.path === top),
    ...files.filter((f) => f.path !== top),
  ];
  const nameOf = (path: string) => path.split("/").at(-1) ?? path;
  const count = new Map<string, number>();
  for (const f of ordered)
    count.set(nameOf(f.path), (count.get(nameOf(f.path)) ?? 0) + 1);
  return ordered.map(({ path }) => ({
    id: path,
    label: count.get(nameOf(path))! > 1 ? path : nameOf(path),
    title: path,
  }));
}

/** The marks of the selected things `selected`, in their order, each key one time (the two
 *  copies of a mirrored piece have one key); `missing`: the things with no place in the text
 *  of the session. */
export function marksOf(
  selected: readonly string[],
  things: Readonly<Record<string, Thing>>,
  places: readonly Place[],
  files: readonly SessionFile[],
): { marks: KeyMark[]; missing: string[] } {
  const marks: KeyMark[] = [];
  const missing: string[] = [];
  for (const name of selected) {
    const place = placeOf(name, things, places);
    const text = files.find((f) => f.path === place?.file)?.text;
    if (place === null || text === undefined) {
      missing.push(name);
      continue;
    }
    const [from, to] = keyRange(text, place);
    if (marks.some((m) => m.file === place.file && m.from === from)) continue;
    const endLine = blockEnd(place, places);
    marks.push({ file: place.file, from, to, line: place.line, endLine });
  }
  return { marks, missing };
}
