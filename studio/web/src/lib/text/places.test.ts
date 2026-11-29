import { expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { recordedCraft, textOf } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  blockEnd,
  firstErrorOf,
  keyRange,
  offsetOf,
  placeOf,
  stepOfError,
  thingsAt,
} from "./places.ts";

const minipoc = recordedCraft("minipoc");
const { things, places } = minipoc.craft;

/** The things at line `line`, column `column` (code points, from 1) of `file`. */
function at(file: string, line: number, column: number): string[] {
  const text = file.endsWith(".txt") ? "notes\n" : textOf(minipoc, file);
  return thingsAt(file, offsetOf(text, line, column), text, places, things);
}

test("a column counts code points: a character outside the BMP before the value is one column", () => {
  // the brief wrote `toBe(9 + 1)` for column 9. Columns count from 1 (the protocol, and the
  // record: `values` at column 1 is the first character). Column 9 is the space after `#`:
  // 8 code points before it, one of them a surrogate pair, so its UTF-16 offset is 8 + 1.
  expect(offsetOf("a: '𝑥' # c\nb: 2", 1, 9)).toBe(8 + 1);
  expect(offsetOf("a: '𝑥' # c\nb: 2", 1, 10)).toBe(9 + 1); // the `c`
  expect(offsetOf("a: '𝑥' # c\nb: 2", 2, 4)).toBe(15); // `2`: line 2 starts at 12
  expect(offsetOf("a\r\nb", 2, 1)).toBe(3);
  // past the end of a line: the end of that line; past the last line: the end of the text
  expect(offsetOf("ab\ncd", 1, 9)).toBe(2);
  expect(offsetOf("ab\ncd", 7, 1)).toBe(5);
});

test("the place of rudder_port is the key `parts.rudder` of aft.yaml", () => {
  const place = placeOf("rudder_port", things, places);
  expect(place).toMatchObject({
    file: "aft.yaml",
    piece: "aft",
    path: ["parts", "rudder"],
    line: 31,
    column: 3,
  });
  // both copies have the one key of the piece
  expect(placeOf("rudder_stbd", things, places)).toBe(place);
  expect(placeOf("front_foil", things, places)).toMatchObject({
    file: "minipoc.yaml",
    piece: null,
    line: 83,
  });
  expect(placeOf("flap_port", things, places)).toMatchObject({ line: 75 });
  expect(placeOf("frames.aft_rake_port", things, places)).toMatchObject({
    file: "aft.yaml",
    line: 23,
  });
  expect(placeOf("references.lifting_surfaces", things, places)).toMatchObject({
    file: "minipoc.yaml",
    line: 134,
  });
  expect(placeOf("no_such_thing", things, places)).toBe(null);
  const lost = {
    ...things,
    lost: { ...things.front_foil, key: ["no", "such"] },
  };
  expect(placeOf("lost", lost, places)).toBe(null);
});

test("the block of a key: its line to the last line of a value under it", () => {
  const rudder = placeOf("rudder_port", things, places)!;
  expect(blockEnd(rudder, places)).toBe(36);
  // a flow mapping on one line: its own line
  expect(blockEnd(placeOf("flap_port", things, places)!, places)).toBe(75);
});

test("the mark of a key holds its name: the key of a block mapping, or the key and its value on one line", () => {
  const text = (file: string) => textOf(minipoc, file);
  const span = (name: string) => {
    const place = placeOf(name, things, places)!;
    const [from, to] = keyRange(text(place.file), place);
    return text(place.file).slice(from, to);
  };
  expect(span("rudder_port")).toBe("rudder");
  expect(span("front_foil")).toBe("front_foil");
  expect(span("flap_port")).toBe(
    "flap_port: {time_constant_s: 0.05, limits_deg: [-7, 15]}",
  );
  expect(span("frames.aft_rake_stbd")).toBe("aft_rake");
});

test("the cursor in the key of a mirrored piece gives both copies, starboard first", () => {
  const rudder = ["rudder_stbd", "rudder_port"];
  expect(at("aft.yaml", 31, 3)).toEqual(rudder); // on the key
  expect(at("aft.yaml", 31, 1)).toEqual(rudder); // before the key, on its line
  expect(at("aft.yaml", 33, 5)).toEqual(rudder); // on a key under it
  expect(at("aft.yaml", 36, 20)).toEqual(rudder); // in a value under it
  expect(at("aft.yaml", 28, 30)).toEqual([
    "frames.aft_rake_stbd",
    "frames.aft_rake_port",
  ]);
  // the table of a part: the things whose key names it
  expect(at("rudder.stations.csv", 2, 3)).toEqual(rudder);
  expect(at("pod.stations.csv", 1, 1)).toEqual(["pod_port", "pod_stbd"]);
  // a thing of the top file
  expect(at("minipoc.yaml", 86, 30)).toEqual(["front_foil"]); // incidence_deg
  expect(at("minipoc.yaml", 75, 20)).toEqual(["flap_port"]);
  expect(at("minipoc.yaml", 134, 4)).toEqual(["references.lifting_surfaces"]);
});

test("the innermost key wins when keys nest", () => {
  const nested = {
    ...things,
    inner: { ...things.front_foil, key: ["parts", "front_foil", "from"] },
  };
  const text = textOf(minipoc, "minipoc.yaml");
  const on = (line: number, column: number) =>
    thingsAt(
      "minipoc.yaml",
      offsetOf(text, line, column),
      text,
      places,
      nested,
    );
  expect(on(86, 30)).toEqual(["inner"]);
  expect(on(84, 8)).toEqual(["front_foil"]);
});

test("the cursor in a comment or in a file that makes nothing gives no thing", () => {
  expect(at("minipoc.yaml", 1, 5)).toEqual([]); // a comment line at the top
  expect(at("aft.yaml", 26, 10)).toEqual([]); // a comment line in the block of aft_rake
  expect(at("aft.yaml", 26, 1)).toEqual([]); // the indent of that comment line
  expect(at("aft.yaml", 31, 50)).toEqual([]); // the comment after the key `rudder`
  expect(at("aft.yaml", 29, 1)).toEqual([]); // an empty line
  expect(at("aft.yaml", 30, 2)).toEqual([]); // `parts:` makes no thing itself
  expect(at("minipoc.yaml", 9, 2)).toEqual([]); // `values:`
  expect(at("notes.txt", 1, 1)).toEqual([]); // a file with no place and named by no key
});

test("the step of an error: the first key of its path, else a table is Parts", () => {
  const error = {
    kind: "K",
    message: "m",
    file: "a.yaml",
    line: 1,
    column: 1,
  };
  expect(stepOfError({ ...error, path: ["parts", "x"] })).toBe("parts");
  expect(stepOfError({ ...error, path: ["use", "aft"] })).toBe("parts");
  expect(stepOfError({ ...error, path: ["axes", "cad"] })).toBe("sources");
  expect(stepOfError({ ...error, path: ["mesh"] })).toBe("mesh");
  expect(stepOfError({ ...error, file: "r.csv", path: [] })).toBe("parts");
  expect(stepOfError({ ...error, path: [] })).toBe(null);
});

test("the first error of a step gives its file and its offset", () => {
  const mistake = recordedCraft("mistake_key");
  const { errors, tree } = mistake.craft;
  const files = mistake.session.files;
  const found = firstErrorOf("parts", errors, tree, files);
  expect(found).not.toBe(null);
  expect(found!.error.kind).toBe("UnknownKey");
  expect(found!.file).toBe("mistake_key.yaml");
  expect(found!.line).toBe(8);
  const text = textOf(mistake, "mistake_key.yaml");
  expect(text.slice(found!.offset!).startsWith("symetric: true")).toBe(true);
  // a step with no error
  expect(firstErrorOf("values", errors, tree, files)).toBe(null);
  // an error with no step (a whole file) belongs to each step in error
  const whole = [{ ...errors[0], path: [] }];
  expect(firstErrorOf("parts", whole, tree, files)?.line).toBe(8);
  // an error in a file that the session does not have: no offset
  const away = [{ ...errors[0], file: "gone.yaml" }];
  expect(firstErrorOf("parts", away, tree, files)).toMatchObject({
    file: "gone.yaml",
    offset: null,
  });
});

test("the place of a thing of the catamaran: the place of its key in the file of its piece", () => {
  const craft = recorded()
    .filter((r) => r.message.type === "craft")
    .at(-1)!.message as CraftMessage;
  const place = placeOf("rudder_port", craft.things, craft.places);
  expect(place).toMatchObject({ file: "aft.yaml", piece: "aft" });
  expect(place!.path).toEqual(["parts", "rudder"]);
  const foil = placeOf("front_foil", craft.things, craft.places);
  expect(foil).toMatchObject({ file: "cat.yaml", piece: null, line: 26 });
});
