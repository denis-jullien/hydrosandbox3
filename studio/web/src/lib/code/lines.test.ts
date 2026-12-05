import { expect, test } from "vitest";
import type { ErrorMessage } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { errorLine, lineOf, thingsOnLine } from "./lines.ts";

const minipoc = {
  code: recordedOf("minipoc", "code"),
  things: recordedOf("minipoc", "craft").things,
};
/** The text of the line `line` (from 1) of the craft file of the MiniPOC. */
const textOf = (line: number) => minipoc.code.text.split("\n")[line - 1];

test("lineOf: the line of front_foil holds its declaration in the craft file", () => {
  const line = lineOf(minipoc.things, ["front_foil"]);
  expect(line).not.toBeNull();
  expect(textOf(line!)).toContain('file.foil("front_foil"');
});

test("lineOf: the line of the first key that has one; null with no such key", () => {
  const front = minipoc.things.front_foil.line;
  // a file thing has no line, a key that the craft does not have is skipped
  const file = Object.keys(minipoc.things).find((k) => k.startsWith("files."));
  expect(minipoc.things[file!].line).toBeNull();
  expect(lineOf(minipoc.things, [file!, "gone", "front_foil"])).toBe(front);
  expect(lineOf(minipoc.things, [file!])).toBeNull();
  expect(lineOf(minipoc.things, [])).toBeNull();
});

test("thingsOnLine: the line of hs.FirstOrder(each.name gives each actuator that this line makes", () => {
  const line =
    minipoc.code.text
      .split("\n")
      .findIndex((text) => text.includes("hs.FirstOrder(each.name")) + 1;
  expect(line).toBeGreaterThan(0);
  const keys = thingsOnLine(minipoc.things, line);
  expect(keys.length).toBeGreaterThan(1);
  for (const key of keys) expect(key.startsWith("actuators.")).toBe(true);
  // each thing whose line is that line, in the order of the things
  expect(keys).toEqual(
    Object.keys(minipoc.things).filter(
      (key) => minipoc.things[key].line === line,
    ),
  );
});

test("thingsOnLine: a line with no thing gives no key", () => {
  expect(textOf(1)).not.toBe("");
  expect(thingsOnLine(minipoc.things, 1)).toEqual([]);
});

test("errorLine (small, the failed load): the line of the joint rake; null for an error of another file", () => {
  const error = recordedOf("small", "error", 3);
  const code = recordedOf("small", "code", 3);
  const rake = recordedOf("small", "craft", 1).things["frames.rake"];
  expect(rake.line).not.toBeNull();
  expect(errorLine(error, code)).toBe(rake.line);
  expect(errorLine({ ...error, file: "other.py" }, code)).toBeNull();
});

test("errorLine: an error with no file is on the craft file; no line, no error or no code gives null", () => {
  const error = recordedOf("small", "error", 3);
  const code = recordedOf("small", "code", 3);
  expect(errorLine({ ...error, file: null }, code)).toBe(error.line);
  // the kinds of the server (LoadLimit, WorkerEnded, ...) have no line
  const ended: ErrorMessage = {
    ...error,
    kind: "WorkerEnded",
    file: null,
    line: null,
  };
  expect(errorLine(ended, code)).toBeNull();
  expect(errorLine(null, code)).toBeNull();
  expect(errorLine(error, null)).toBeNull();
});
