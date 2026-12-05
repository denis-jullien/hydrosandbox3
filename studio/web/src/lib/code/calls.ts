// The calls of the Python text around a line, from the syntax tree of the code card
// (@codemirror/lang-python). A thing is declared by a call that can take more than one line;
// its line (`Thing.line`) is the first line of that call. So the cursor on any line of the call
// finds the thing, and the mark of a selected thing covers each line of its call. The functions
// are pure; code/editor.ts gives them its tree and its text.
import type { syntaxTree } from "@codemirror/language";
import type { Text } from "@codemirror/state";

/** A syntax tree of the text, and a node of it. */
type Tree = ReturnType<typeof syntaxTree>;
type Node = ReturnType<Tree["resolveInner"]>;

const CALL = "CallExpression";

/** The lines (from 1) that the cursor at `pos` can select by, in their order: the line of the
 *  cursor, then the first line of each call around the cursor, from the inside out, then the
 *  first line of each call around the first word of the line (each line one time). So the
 *  cursor after the last bracket of a call, or after a comma that follows it, is on that call. */
export function linesAround(tree: Tree, doc: Text, pos: number): number[] {
  const line = doc.lineAt(pos);
  const word = line.from + (line.text.length - line.text.trimStart().length);
  const lines = [line.number];
  for (const [at, side] of [
    [pos, -1],
    [word, 1],
  ] as const)
    for (
      let node: Node | null = tree.resolveInner(at, side);
      node !== null;
      node = node.parent
    ) {
      if (node.name !== CALL) continue;
      const first = doc.lineAt(node.from).number;
      if (!lines.includes(first)) lines.push(first);
    }
  return lines;
}

/** The last line of the largest call that starts on the line `line` (from 1); `line` when no
 *  call starts on it. */
export function callEnd(tree: Tree, doc: Text, line: number): number {
  const { from, to } = doc.line(line);
  let end = line;
  tree.iterate({
    from,
    to,
    enter(node) {
      if (node.name === CALL && node.from >= from && node.from <= to)
        end = Math.max(end, doc.lineAt(node.to).number);
    },
  });
  return end;
}
