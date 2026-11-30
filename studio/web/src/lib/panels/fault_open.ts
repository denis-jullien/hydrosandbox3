// The rule of a fault that opens the text card (design 12 of the page redesign). When the
// text gets errors, the card opens at the first error with no click. A person who closes the
// card while the same errors stay does not get it again: a new craft message with the same
// errors and a new generation does not open it. New errors open it again, and so do the same
// errors after a craft with no error. The functions are pure; Workbench.svelte runs the rule
// at each craft message.
import type { CraftMessage } from "#lib/link/protocol.ts";

/** The key of the errors of `craft`: null with no craft or no error; else a text made of the
 *  file, the line and the message of each error, in their order. The generation is not in
 *  it: the same errors of two generations have the same key. */
export function errorsKey(
  craft: Pick<CraftMessage, "errors"> | null,
): string | null {
  if (craft === null || craft.errors.length === 0) return null;
  // JSON: a separator in a message cannot make two lists of errors look the same
  return JSON.stringify(
    craft.errors.map((error) => [error.file, error.line, error.message]),
  );
}

/** Which keys of errors open the text card: each new key one time. */
export class FaultOpen {
  private last: string | null = null;

  /** True one time for each new key that is not null: the text card opens then. The same key
   *  again gives false. Null (no error) forgets the last key and gives false. */
  take(key: string | null): boolean {
    if (key === this.last) return false;
    this.last = key;
    return key !== null;
  }
}
