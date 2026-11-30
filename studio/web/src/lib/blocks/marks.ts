// The word of a mark (design 7.2 of the page redesign): the hover text and the name for a
// screen reader of the block Mark, and the first word of the hover text of a row of the tree.
// The protocol ids `busy` and `unchecked` are not words for a person.
import type { Mark } from "#lib/link/protocol.ts";

const WORDS: Record<Mark, string> = {
  checked: "checked",
  fault: "fault",
  busy: "waits",
  unchecked: "not checked",
};

/** The word of the mark `mark`. */
export function markWord(mark: Mark): string {
  return WORDS[mark];
}
