import { expect, test } from "vitest";
import type {
  CodeMessage,
  CraftMessage,
  ErrorMessage,
} from "#lib/link/protocol.ts";
import { recorded, recordedOf } from "#lib/testing/record.ts";
import {
  cardLine,
  cursorThings,
  errorLine,
  isCurrent,
  lineOf,
  markedLines,
  thingsOnLine,
} from "./lines.ts";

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

test("thingsOnLine: a line with no thing gives no key; the line of front_foil gives front_foil", () => {
  expect(textOf(1)).not.toBe("");
  expect(thingsOnLine(minipoc.things, 1)).toEqual([]);
  const front = minipoc.things.front_foil.line!;
  expect(thingsOnLine(minipoc.things, front)).toEqual(["front_foil"]);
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

/** The craft and the code that the page holds after each message of the small story (the
 *  last of each type), with the step and the type of the message. */
function story() {
  const held: {
    step: number;
    type: string;
    craft: CraftMessage | null;
    code: CodeMessage | null;
  }[] = [];
  let craft: CraftMessage | null = null;
  let code: CodeMessage | null = null;
  for (let step = 1; step <= 5; step += 1) {
    const before = recorded("small", step - 1).length;
    for (const { message } of recorded("small", step).slice(before)) {
      if (message.type === "craft") craft = message;
      if (message.type === "code") code = message;
      held.push({ step, type: message.type, craft, code });
    }
  }
  return held;
}

test("isCurrent (small): the craft is of the text shown after a good load; not after a failed load or between a new text and its craft", () => {
  const held = story();
  const endOf = (step: number) => held.filter((h) => h.step === step).at(-1)!;
  // the open, the mass 13, the first text again, the twist: the craft of the text shown
  for (const step of [1, 2, 4, 5]) {
    const { craft, code } = endOf(step);
    expect(isCurrent(craft, code)).toBe(true);
  }
  // step 3: the load failed; the text shown is the failed text, the craft is the last good one
  const failed = endOf(3);
  expect(failed.code!.digest).not.toBe(failed.craft!.code);
  expect(isCurrent(failed.craft, failed.code)).toBe(false);
  // step 2: the new text comes before its craft
  const between = held.find((h) => h.step === 2 && h.type === "code")!;
  expect(isCurrent(between.craft, between.code)).toBe(false);
  expect(isCurrent(null, endOf(1).code)).toBe(false);
  expect(isCurrent(endOf(1).craft, null)).toBe(false);
});

test("markedLines and cursorThings: the lines and the things of the craft only while the craft is of the text shown", () => {
  const good = {
    craft: recordedOf("small", "craft", 1),
    code: recordedOf("small", "code", 1),
  };
  const failedCode = recordedOf("small", "code", 3);
  const rake = good.craft.things["frames.rake"].line!;
  const wing = good.craft.things.wing.line!;
  expect(
    markedLines(good.craft, good.code, [
      "wing",
      "files.hull.stl",
      "frames.rake",
    ]),
  ).toEqual([wing, rake]);
  expect(markedLines(good.craft, failedCode, ["wing", "frames.rake"])).toEqual(
    [],
  );
  // the first line of the list that declares things: the cursor line, then the first line of
  // each call around the cursor
  expect(cursorThings(good.craft, good.code, [rake - 1, rake])).toEqual([
    "frames.rake",
  ]);
  expect(cursorThings(good.craft, good.code, [rake - 1])).toEqual([]);
  expect(cursorThings(good.craft, failedCode, [rake])).toEqual([]);
  expect(cursorThings(null, good.code, [rake])).toEqual([]);
});

test("cardLine: the file of the code, and a quiet note while the marks of the things are absent", () => {
  const craft = recordedOf("small", "craft", 1);
  const code = recordedOf("small", "code", 1);
  expect(cardLine(craft, code)).toBe("small.py");
  expect(cardLine(craft, recordedOf("small", "code", 3))).toBe(
    "small.py (the marks of the things come back with the next good picture)",
  );
  expect(cardLine(craft, null)).toBeNull();
});
