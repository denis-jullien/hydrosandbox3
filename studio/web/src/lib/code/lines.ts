// The two ways between a thing and a line of the craft file, and the line of an error. A thing
// has one line (`Thing.line`: the line that declares it), or none (a thing that the core makes,
// an outside file). More than one thing can have the same line: a loop or a helper function
// makes a port and a starboard part on one line. The functions are pure; the code card
// (panels/CodeCard.svelte) shows their result.
import type { CodeMessage, ErrorMessage, Thing } from "#lib/link/protocol.ts";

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
