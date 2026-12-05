// The two ways between a thing and a line of the craft file, and the line of an error. A thing
// has one line (`Thing.line`: the line that declares it), or none (a thing that the core makes,
// an outside file). More than one thing can have the same line: a loop or a helper function
// makes a port and a starboard part on one line. The functions are pure; the code card
// (panels/CodeCard.svelte) shows their result.
import type {
  CodeMessage,
  CraftMessage,
  ErrorMessage,
  Thing,
} from "#lib/link/protocol.ts";

/** The keys of the things that the line `line` (from 1) declares, in the order of `things`. A
 *  line with no thing gives no key. */
export function thingsOnLine(
  things: Readonly<Record<string, Thing>>,
  line: number,
): string[] {
  return Object.keys(things).filter((key) => things[key].line === line);
}

/** The line of the first of `keys` that the craft has with a line, or null. */
export function lineOf(
  things: Readonly<Record<string, Thing>>,
  keys: readonly string[],
): number | null {
  for (const key of keys) {
    const line = things[key]?.line ?? null;
    if (line !== null) return line;
  }
  return null;
}

/** The line of `error` in the text of `code`, or null: with no error, no code, or an error with
 *  no line (the kinds that the server makes have none), and for an error of another file. An
 *  error with no file is an error of the craft file. */
export function errorLine(
  error: ErrorMessage | null,
  code: CodeMessage | null,
): number | null {
  if (error === null || code === null || error.line === null) return null;
  if (error.file !== null && error.file !== code.file) return null;
  return error.line;
}

/** True when `craft` was made from the text of `code` (`craft.code` is its digest). Only then
 *  are the lines of its things the lines of the text shown: after a load that failed the text
 *  is the failed text, and a new text comes before its craft. */
export function isCurrent(
  craft: CraftMessage | null,
  code: CodeMessage | null,
): boolean {
  return craft !== null && code !== null && craft.code === code.digest;
}

/** The lines of the things `keys` that have a line, while the craft is of the text shown
 *  (`isCurrent`); else none. */
export function markedLines(
  craft: CraftMessage | null,
  code: CodeMessage | null,
  keys: readonly string[],
): number[] {
  if (craft === null || !isCurrent(craft, code)) return [];
  return keys.flatMap((key) => {
    const line = craft.things[key]?.line ?? null;
    return line === null ? [] : [line];
  });
}

/** The things that a cursor selects: those of the first of `lines` that declares things (the
 *  line of the cursor, then the first line of each call around it: code/calls.ts), while the
 *  craft is of the text shown; else none. */
export function cursorThings(
  craft: CraftMessage | null,
  code: CodeMessage | null,
  lines: readonly number[],
): string[] {
  if (craft === null || !isCurrent(craft, code)) return [];
  for (const line of lines) {
    const keys = thingsOnLine(craft.things, line);
    if (keys.length > 0) return keys;
  }
  return [];
}

/** The line in the title of the code card: the name of the file, with a quiet note while the
 *  marks of the things are absent (`isCurrent` is false); null before the text comes. */
export function cardLine(
  craft: CraftMessage | null,
  code: CodeMessage | null,
): string | null {
  if (code === null) return null;
  if (isCurrent(craft, code)) return code.file;
  return `${code.file} (the marks of the things come back with the next good picture)`;
}
