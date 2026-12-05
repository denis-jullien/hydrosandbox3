import { expect, test } from "vitest";
import type {
  CraftMessage,
  JobMessage,
  SourceMessage,
} from "#lib/link/protocol.ts";
import type { SourceData } from "#lib/link/session.svelte.ts";
import { drawn } from "#lib/testing/drawn.ts";
import {
  CURVES,
  curveOf,
  curvePaths,
  elementWords,
  madeSourceOf,
  sectionPath,
  sectionPoints,
  sourceStateOf,
  sourceWords,
  type MadeSource,
} from "./source.ts";

const FRONT = "assets/front_251017_v4.foil";
const { session } = drawn("minipoc");
/** The made source of `file` in the record. */
function madeOf(file: string): MadeSource {
  const data = session.sources.get(file)!;
  if ("error" in data.message) throw new Error(`no curves for ${file}`);
  return { message: data.message, arrays: data.arrays };
}
const front = madeOf(FRONT);

/** The craft of the record with the digest `digest` for the source of the front file. */
function craftWith(digest: string): CraftMessage {
  const craft = structuredClone(session.craft!);
  craft.files = craft.files.map((file) =>
    file.shown === FRONT ? { ...file, source: digest } : file,
  );
  return craft;
}

/** The held sources of the record with `message` for its file. */
function heldWith(message: SourceMessage): Map<string, SourceData> {
  return new Map([
    ...session.sources,
    [message.file, { message, arrays: {}, current: true }],
  ]);
}

const sourcesJob = (state: JobMessage["state"]): JobMessage => ({
  type: "job",
  id: 2004,
  picture: 2,
  name: "sources",
  state,
  fraction: null,
  message: null,
  thing: null,
  things: [`files.${FRONT}`],
  t_s: 0,
});

test("a held source is drawn only when its digest is the digest of its file in the craft shown", () => {
  const shown = { craft: session.craft, craftOfThisLink: true };
  const made = sourceStateOf(shown, session.sources, [], FRONT);
  expect(made.state).toBe("made");
  expect(madeSourceOf(made)).toBe(front.message);
  expect(sourceWords(made)).toBe(null);
  // a new digest in the craft (a change of the incidence): the curves are made again
  const other = { craft: craftWith("another digest"), craftOfThisLink: true };
  const again = sourceStateOf(other, session.sources, [], FRONT);
  expect(again).toEqual({ state: "made again", waits: false });
  expect(madeSourceOf(again)).toBe(null);
  expect(sourceWords(again)).toBe(
    "the curves and the axes of the file are made again",
  );
  // while a job `sources` of the file waits or runs, the words say that they wait for it
  for (const state of ["waiting", "running"] as const) {
    const waits = sourceStateOf(
      other,
      session.sources,
      [sourcesJob(state)],
      FRONT,
    );
    expect(waits).toEqual({ state: "made again", waits: true });
    expect(sourceWords(waits)).toBe(
      "the curves and the axes of the file are made again: they wait for the job sources",
    );
  }
  // a job that ended, or a job of another file, is not waited for
  expect(
    sourceStateOf(other, session.sources, [sourcesJob("done")], FRONT),
  ).toEqual({ state: "made again", waits: false });
  expect(
    sourceStateOf(
      other,
      session.sources,
      [{ ...sourcesJob("waiting"), things: ["files.other.foil"] }],
      FRONT,
    ),
  ).toEqual({ state: "made again", waits: false });
});

test("a stopped or failed source of the digest of the craft says so, and that a change makes the curves again", () => {
  const digest = session.craft!.files.find((f) => f.shown === FRONT)!.source;
  const shown = { craft: session.craft, craftOfThisLink: true };
  const stopped = heldWith({
    type: "source",
    file: FRONT,
    digest,
    error: { kind: "Stopped", message: "the server words" },
    t_s: 0,
  });
  const state = sourceStateOf(shown, stopped, [], FRONT);
  expect(state).toEqual({ state: "stopped" });
  expect(madeSourceOf(state)).toBe(null);
  expect(sourceWords(state)).toBe(
    "the job sources was stopped: no curves. A change of the file or of its parts makes the curves again",
  );
  const failed = heldWith({
    type: "source",
    file: FRONT,
    digest,
    error: { kind: "InvalidDefinition", message: "the file is not JSON" },
    t_s: 0,
  });
  const fails = sourceStateOf(shown, failed, [], FRONT);
  expect(fails).toEqual({ state: "failed", message: "the file is not JSON" });
  expect(sourceWords(fails)).toBe(
    "the job sources failed for this file: the file is not JSON. A change of the file or of its parts makes the curves again",
  );
  // a stopped source of another digest is old too: the curves are made again
  expect(
    sourceStateOf(
      { craft: craftWith("another digest"), craftOfThisLink: true },
      stopped,
      [],
      FRONT,
    ),
  ).toEqual({ state: "made again", waits: false });
});

test("a source of an earlier link is not drawn: not before the craft of the new link, and not until it comes again", () => {
  const before = { craft: session.craft, craftOfThisLink: false };
  expect(sourceStateOf(before, session.sources, [], FRONT).state).toBe(
    "made again",
  );
  const old = new Map(
    [...session.sources].map(([file, data]) => [
      file,
      { ...data, current: false },
    ]),
  );
  const now = { craft: session.craft, craftOfThisLink: true };
  expect(sourceStateOf(now, old, [], FRONT).state).toBe("made again");
  // a file that the craft does not have
  expect(sourceStateOf(now, session.sources, [], "gone.foil").state).toBe(
    "made again",
  );
});

test("the rows of a curve of one element are the rows first to first + count of its arrays", () => {
  const element = front.message.elements.find(
    (each) => each.name === "WingIBPort",
  )!;
  expect(element.part).toBe("front_foil");
  const chord = curveOf(front, element, "chord_m");
  const { first, count } = element;
  expect(chord.span).toEqual(
    (front.arrays.span_m as Float32Array).subarray(first, first + count),
  );
  expect(chord.values).toEqual(
    (front.arrays.chord_m as Float32Array).subarray(first, first + count),
  );
  expect(chord.values.length).toBe(33);
  // the four curves: chord, sweep, twist and section, each with its unit
  expect(CURVES.map((curve) => [curve.name, curve.label, curve.unit])).toEqual([
    ["chord_m", "chord", "m"],
    ["sweep_m", "sweep", "m"],
    ["twist_deg", "twist", "deg"],
    ["section", "section", "index"],
  ]);
  // one line for each element of a part, and the range of the values of all of them
  const drawing = curvePaths(front, "chord_m", { w: 200, h: 60 });
  expect(drawing.lines.map((line) => line.element)).toEqual(
    front.message.elements.filter((each) => each.part !== null),
  );
  const all = front.arrays.chord_m as Float32Array;
  expect(drawing.low).toBe(Math.min(...all));
  expect(drawing.high).toBe(Math.max(...all));
  expect(drawing.lines[0].d.startsWith("M")).toBe(true);
  expect(drawing.lines[0].d.split("L").length).toBe(33);
});

test("the points of a section: its upper points, then its lower points, two numbers each", () => {
  const section = front.message.sections[0];
  const points = sectionPoints(front, section);
  expect(points.length).toBe(2 * section.count);
  const all = front.arrays.section_points as Float32Array;
  expect(points).toEqual(
    all.subarray(2 * section.first, 2 * (section.first + section.count)),
  );
  // two lines in the box, x along the chord: the upper side and the lower side, each from
  // the leading edge (the airfoil holds each side so)
  const d = sectionPath(points, section.upper, { w: 200, h: 40 });
  expect(d.startsWith("M")).toBe(true);
  expect(d.split("M").length - 1).toBe(2);
  expect(d.split("L").length + 1).toBe(section.count);
});

test("the lower side of a section starts at the count of the upper points that the server gives, not where x goes back", () => {
  // an upper side whose x goes back once (a hook at the trailing edge), then the lower side
  const points = [0, 0, 0.5, 0.1, 1, 0, 0.9, 0.01, 0, 0, 0.5, -0.1, 1, 0];
  const d = sectionPath(points, 4, { w: 100, h: 40 });
  const lines = d.split("M").slice(1);
  expect(lines.length).toBe(2);
  expect(lines.map((line) => line.split("L").length)).toEqual([4, 3]);
});

test("an element with no part has the words not used by a part", () => {
  expect(elementWords({ name: "Spare", part: null, first: 0, count: 0 })).toBe(
    "not used by a part",
  );
  expect(
    elementWords({
      name: "StrutPort",
      part: "front_strut_port",
      first: 0,
      count: 33,
    }),
  ).toBe("front_strut_port");
  // a source with no curve (a reference) has no line
  const hull = madeOf("assets/MINIPOC_2m_cut.stl");
  expect(curvePaths(hull, "chord_m", { w: 200, h: 60 }).lines).toEqual([]);
});
