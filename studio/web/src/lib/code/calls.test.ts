import { expect, test } from "vitest";
import { Text } from "@codemirror/state";
import { python } from "@codemirror/lang-python";
import { callEnd, linesAround } from "./calls.ts";

// a call over five lines with a comment line in it (yaw, line 2), a call with a call inside it
// (wing, line 7), and two calls in one statement, each over two lines (a, line 12; b, line 14)
const TEXT = `def craft(p):
    yaw = hs.Joint(
        "yaw",
        # the pivot
        (0.0, 0.0, 0.3),
        axis=(0.0, 0.0, 1.0))
    wing = hs.Foil("wing",
                   sections=(hs.Section(1,
                                        2),
                             3))
    return wing, [wing,
                  file.strut("a",
                             1),
                  file.strut("b",
                             2)]
`;
const doc = Text.of(TEXT.split("\n"));
const tree = python().language.parser.parse(TEXT);
const start = (line: number) => doc.line(line).from;
const end = (line: number) => doc.line(line).to;

test("linesAround: the line of the cursor, then the first line of each call around it, from the inside out", () => {
  expect(linesAround(tree, doc, start(3))).toEqual([3, 2]);
  expect(linesAround(tree, doc, start(4) + 10)).toEqual([4, 2]); // in the comment
  expect(linesAround(tree, doc, end(6))).toEqual([6, 2]); // after the last bracket
  expect(linesAround(tree, doc, start(6))).toEqual([6, 2]);
  expect(linesAround(tree, doc, start(9) + 40)).toEqual([9, 8, 7]);
  expect(linesAround(tree, doc, end(10))).toEqual([10, 7]);
  expect(linesAround(tree, doc, end(13))).toEqual([13, 12]);
  expect(linesAround(tree, doc, start(15))).toEqual([15, 14]);
  // in no call
  expect(linesAround(tree, doc, end(11))).toEqual([11]);
  expect(linesAround(tree, doc, start(1))).toEqual([1]);
  expect(linesAround(tree, doc, start(16))).toEqual([16]);
});

test("callEnd: the last line of the largest call that starts on the line; the line itself with no call", () => {
  expect(callEnd(tree, doc, 2)).toBe(6);
  expect(callEnd(tree, doc, 7)).toBe(10);
  expect(callEnd(tree, doc, 8)).toBe(9);
  expect(callEnd(tree, doc, 12)).toBe(13);
  expect(callEnd(tree, doc, 14)).toBe(15);
  expect(callEnd(tree, doc, 11)).toBe(11);
  expect(callEnd(tree, doc, 1)).toBe(1);
});
