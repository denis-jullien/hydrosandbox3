import { expect, test } from "vitest";
import type {
  ErrorMessage,
  LiveLinkMessage,
  LivePoseMessage,
  LiveRunMessage,
} from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { liveStep, recorded, recordedOf } from "#lib/testing/record.ts";
import {
  bandLine,
  bandOf,
  chipShown,
  errorCount,
  headerLines,
  kindOf,
  kindText,
  liveBand,
  linkWords,
  plantWords,
  subjectOf,
} from "./shell.ts";
import { findNode, nodeOfSelection, withLive } from "./tree.ts";

const craft = recordedOf("minipoc", "craft");
const tree = recordedOf("minipoc", "tree").nodes;
const small = recordedOf("small", "craft");
const smallTree = recordedOf("small", "tree").nodes;

const NOTHING = { things: [], inside: null, group: null, gate: null };

/** A session with the messages of the first `upTo` steps of the small record (no link). */
function played(upTo?: number): Session {
  const session = new Session();
  for (const { message } of recorded("small", upTo))
    session.receive(message, {});
  return session;
}

const error: ErrorMessage = recordedOf("small", "error");

const info = recordedOf("small", "session");
/** The craft of picture 2 (the craft shown before the failed load of picture 3), of the link
 *  now; and no craft. */
const shown = {
  craft: recordedOf("small", "craft", 2),
  craftOfThisLink: true,
};
const none = { craft: null, craftOfThisLink: false };

/** An error of the kind `kind` of picture `picture`, with no place in a file. */
const ofKind = (kind: string, picture = 3): ErrorMessage => ({
  ...error,
  kind,
  picture,
  file: null,
  line: null,
});

test("the band words of an error of the load name its file, else the craft file", () => {
  expect(bandLine(error, info, none)).toEqual({
    sign: "✗",
    text: "small.py has 1 error",
  });
  expect(bandLine(error, info, shown)).toEqual({
    sign: "⚠",
    text: "old: small.py has 1 error",
  });
  const other = { ...error, kind: "UnknownKeys", file: "parts/wing.foil" };
  expect(bandLine(other, info, none).text).toBe("parts/wing.foil has 1 error");
  const nowhere = { ...error, kind: "UnknownKeys", file: null };
  expect(bandLine(nowhere, info, none).text).toBe("small.py has 1 error");
  expect(bandLine(nowhere, null, none).text).toBe("the craft file has 1 error");
});

test("the band words of the time limit of a load name its seconds", () => {
  const limit = { ...ofKind("LoadLimit"), file: "small.py" };
  expect(bandLine(limit, { ...info, load_limit_s: 2 }, none)).toEqual({
    sign: "✗",
    text: "the craft file ran for more than 2 s",
  });
  expect(bandLine(limit, info, shown)).toEqual({
    sign: "⚠",
    text: "old: the craft file ran for more than 10 s",
  });
  expect(bandLine(limit, null, none).text).toBe(
    "the craft file ran for more than its time limit",
  );
});

test("the band words of the memory limit, of an end of the worker, of a fault of the studio and of a worker that is not ready", () => {
  const words: [string, string][] = [
    ["MemoryError", "the craft file passed the memory limit"],
    [
      "WorkerEnded",
      "the worker process ended: change the craft file to load it again",
    ],
    ["InternalError", "a fault of the studio: see the log of the server"],
    ["WorkerNotReady", "the worker process is not ready"],
  ];
  for (const [kind, text] of words) {
    expect(bandLine(ofKind(kind), info, none)).toEqual({ sign: "✗", text });
    expect(bandLine(ofKind(kind), info, shown)).toEqual({
      sign: "⚠",
      text: `old: ${text}`,
    });
  }
});

test("an error of the picture shown (an end of the worker while idle) is not old: no prefix", () => {
  const ended = ofKind("WorkerEnded", shown.craft.picture);
  expect(bandLine(ended, info, shown)).toEqual({
    sign: "⚠",
    text: "the worker process ended: change the craft file to load it again",
  });
  // a craft of an earlier link is old, whatever the numbers
  expect(bandLine(ended, info, { ...shown, craftOfThisLink: false })).toEqual({
    sign: "⚠",
    text: "old: the worker process ended: change the craft file to load it again",
  });
});

test("the band of a session: no line with no error; after the failed load the old picture stays", () => {
  const link = {
    refused: null,
    lost: false,
    slow: false,
    link: "open" as const,
    awaitingPicture: false,
    info,
  };
  expect(bandOf({ ...link, ...shown, error: null })).toEqual([]);
  expect(bandOf(played(3))).toEqual([
    { sign: "⚠", text: "old: small.py has 1 error" },
  ]);
  expect(bandOf(played(4))).toEqual([]);
});

test("the band words of a stopped cut are the words of the server; the foot says 1 error", () => {
  const message =
    "the cut of front_foil was stopped; change the craft file or its solid file to cut it again";
  const stopped = { ...ofKind("CutStopped", shown.craft.picture), message };
  expect(bandLine(stopped, info, shown)).toEqual({ sign: "⚠", text: message });
  expect(errorCount(stopped)).toBe("1 error");
});

test("the foot counts a file error only when the error names a file", () => {
  expect(errorCount(null)).toBe("0 file errors");
  expect(errorCount(error)).toBe("1 file error");
  expect(errorCount(ofKind("WorkerEnded"))).toBe("1 error");
});

test("nothing selected: no subject", () => {
  expect(subjectOf(craft, tree, NOTHING, null)).toBe(null);
  const foil = { ...NOTHING, things: ["front_foil"] };
  expect(subjectOf(null, tree, foil, null)).toBe(null);
});

test("a thing: its name on the screen and the kind of its row; a reference and a joint have no prefix", () => {
  const selected = { ...NOTHING, things: ["front_foil"] };
  expect(subjectOf(craft, tree, selected, null)).toEqual({
    thing: "front_foil",
    title: "front_foil",
    kind: "foil",
    inside: null,
  });
  const reference = { ...NOTHING, things: ["references.MINIPOC_2m_cut"] };
  expect(subjectOf(craft, tree, reference, null)).toEqual({
    thing: "references.MINIPOC_2m_cut",
    title: "MINIPOC_2m_cut",
    kind: "reference",
    inside: null,
  });
  const joint = { ...NOTHING, things: ["frames.yaw_port"] };
  expect(subjectOf(craft, tree, joint, null)?.title).toBe("yaw_port");
});

test("two things: the subject is the first thing that the craft has", () => {
  const pair = { ...NOTHING, things: ["no_such_thing", "elevator_stbd"] };
  expect(subjectOf(craft, tree, pair, null)?.thing).toBe("elevator_stbd");
  // the place inside is of the first selected thing: not of the subject when the craft has
  // no first thing
  const away = { ...pair, inside: "flaps.no_such_flap" };
  expect(subjectOf(craft, tree, away, null)).toEqual({
    thing: "elevator_stbd",
    title: "elevator_stbd",
    kind: "foil",
    inside: null,
  });
});

test("two things selected and a clicked row: the subject is the thing of the row, as the tree and the crumb show", () => {
  const selected = { ...NOTHING, things: ["rudder_stbd", "rudder_port"] };
  const clicked = "struts/rudder_port";
  const id = nodeOfSelection(tree, selected, clicked);
  expect(id).toBe(clicked);
  const row = findNode(tree, id!)!;
  expect(subjectOf(craft, tree, selected, row)).toEqual({
    thing: "rudder_port",
    title: "rudder_port",
    kind: "strut",
    inside: null,
  });
  // a row whose thing is not selected does not give the subject
  const other = findNode(tree, "foils/front_foil")!;
  expect(subjectOf(craft, tree, selected, other)?.thing).toBe("rudder_stbd");
});

test("a flap: the title is the name of the flap, the kind is flap", () => {
  const row = findNode(tree, "foils/front_foil/flaps/flap_port")!;
  const selected = {
    ...NOTHING,
    things: ["flaps.flap_port"],
    inside: "flaps.flap_port",
  };
  expect(subjectOf(craft, tree, selected, row)).toEqual({
    thing: "flaps.flap_port",
    title: "flap_port",
    kind: "flap",
    inside: "flaps.flap_port",
  });
});

test("the kind of a thing is the kind of its row (the icon of the server)", () => {
  expect(kindOf(tree, craft, "rudder_port", null)).toBe("strut");
  expect(kindOf(tree, craft, "front_foil", null)).toBe("foil");
  expect(kindOf(tree, craft, "frames.rake_port", null)).toBe("joint");
  expect(kindOf(tree, craft, "actuators.yaw_port", null)).toBe("actuator");
  expect(kindOf(tree, craft, "files.assets/MINIPOC_2m_cut.stl", null)).toBe(
    "reference",
  );
  // a place inside that no row has: the row of the thing
  expect(kindOf(tree, craft, "front_foil", "flaps.no_such_flap")).toBe("foil");
  // a thing with no row: the kind of the thing
  expect(kindOf([], craft, "rudder_port", null)).toBe("strut");
  expect(kindOf(tree, craft, "references.MINIPOC_2m_cut", null)).toBe(
    "reference",
  );
});

test("the kind word of a subject has a space for a `_` of the kind of its row: a point mass is `point mass`", () => {
  const selected = { ...NOTHING, things: ["ballast"] };
  const id = nodeOfSelection(smallTree, selected, null);
  const row = id === null ? null : findNode(smallTree, id);
  expect(row?.icon).toBe("point_mass");
  expect(subjectOf(small, smallTree, selected, row)).toEqual({
    thing: "ballast",
    title: "ballast",
    kind: "point mass",
    inside: null,
  });
});

test("the word of a kind from the icon name of the server: a `_` is a space, nothing else changes", () => {
  expect(kindText("point_mass")).toBe("point mass");
  expect(kindText("a_new_kind")).toBe("a new kind");
  expect(kindText("strut")).toBe("strut");
  expect(kindText("")).toBe("");
});

test("a group: the label and the kind of the row; no thing, no place", () => {
  const foils = findNode(tree, "foils")!;
  expect(subjectOf(craft, tree, { ...NOTHING, group: "foils" }, foils)).toEqual(
    { thing: null, title: "Foils", kind: "group", inside: null },
  );
  // a group that the tree has no row for: its key, and no kind
  expect(subjectOf(craft, tree, { ...NOTHING, group: "foils" }, null)).toEqual({
    thing: null,
    title: "foils",
    kind: null,
    inside: null,
  });
  // a gate: its key with no row
  expect(subjectOf(craft, tree, { ...NOTHING, gate: "normals" }, null)).toEqual(
    { thing: null, title: "normals", kind: null, inside: null },
  );
});

test("the words of the link: good, lost, connecting", () => {
  expect(linkWords({ lost: false, link: "open" })).toBe("link good");
  expect(linkWords({ lost: false, link: "connecting" })).toBe("connecting");
  expect(linkWords({ lost: false, link: "closed" })).toBe("connecting");
  // lost stays until the session of the next link: an open socket is not yet a good link
  expect(linkWords({ lost: true, link: "closed" })).toBe("no link");
  expect(linkWords({ lost: true, link: "open" })).toBe("no link");
});

test("the lines of the header: none for a good session with a view", () => {
  const session = played();
  session.backend = "Back end: WebGL2 (asked by the page parameter)";
  expect(headerLines(session)).toEqual([]);
  session.backend = "Back end: starting";
  expect(headerLines(session)).toEqual([]);
});

test("the state chip shows for a craft or an error of the link now: not before, not with the link lost, not while a new link waits for its picture", () => {
  const session = played(1);
  expect(chipShown(session)).toBe(true);
  expect(chipShown(new Session())).toBe(false); // no craft yet
  session.lost = true;
  session.link = "closed";
  expect(chipShown(session)).toBe(false);
  // a new link: its session came, its picture did not
  const open = recorded("small", 1);
  session.link = "open";
  session.receive(open[0].message, {});
  expect(session.awaitingPicture).toBe(true);
  expect(chipShown(session)).toBe(false);
  // its picture comes: the chip is back
  for (const { message } of open.slice(1)) session.receive(message, {});
  expect(chipShown(session)).toBe(true);
  // an error with no craft: the chip lists it
  const alone = new Session();
  alone.receive(open[0].message, {});
  alone.receive(error, {});
  alone.receive({ ...recordedOf("small", "picture", 3) }, {});
  expect(alone.craft).toBe(null);
  expect(chipShown(alone)).toBe(true);
});

test("the lines of the header: a lost link, then a view that did not start", () => {
  const session = played();
  session.lost = true;
  session.link = "closed";
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  session.backend = "The 3-D view did not start: no WebGL2";
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
    { sign: "✗", text: "The 3-D view did not start: no WebGL2" },
  ]);
});

// The live desk (design 8.2): the band, the foot line and the subject of a LIVE row.

const runOf = (
  match: LiveRunMessage["match"],
  match_reason: string | null,
): LiveRunMessage => ({
  ...recordedOf("live_minipoc", "live_run", liveStep("running")),
  match,
  match_reason,
});
const linkOf = (
  state: LiveLinkMessage["state"],
  note: string | null = null,
): LiveLinkMessage => ({
  type: "live_link",
  state,
  note,
  since_s: 0,
  source: state === "no tap" ? null : "plant",
  t_s: 0,
});
const poseAt = (time_s: number) => ({
  message: {
    ...recordedOf("live_minipoc", "live_pose", liveStep("running")),
    time_s,
  } satisfies LivePoseMessage,
});
const same = runOf("same", null);

test("the band of a faulted plant: the time of the last pose, the first health line, and what to do (8.2, verbatim)", () => {
  expect(
    liveBand({
      link: linkOf("faulted", "fault, not a number in gamma"),
      run: same,
      pose: poseAt(12.06),
    }),
  ).toEqual([
    {
      sign: "✗",
      text: "The plant faulted at t = 12.060 s: fault, not a number in gamma. Reset the plant.",
    },
  ]);
  // the tap has no health line: its note is the word "faulted"; no pose: no time
  expect(
    liveBand({ link: linkOf("faulted", "faulted"), run: same, pose: null }),
  ).toEqual([{ sign: "✗", text: "The plant faulted. Reset the plant." }]);
});

test("the band of a stale link: the seconds of the note of the tap (8.2, verbatim); the page has no clock for it", () => {
  expect(
    liveBand({
      link: linkOf("stale", "no message for 4 s"),
      run: same,
      pose: poseAt(2.06),
    }),
  ).toEqual([{ sign: "⚠", text: "No message from the plant for 4 s." }]);
  expect(
    liveBand({ link: linkOf("stale", null), run: same, pose: null }),
  ).toEqual([{ sign: "⚠", text: "No message from the plant." }]);
});

test("the band of a plant that flies another craft: the reason of the tap (8.2, verbatim)", () => {
  expect(
    liveBand({
      link: linkOf("running"),
      run: runOf("other", "the mechanism differs"),
      pose: poseAt(1),
    }),
  ).toEqual([
    {
      sign: "⚠",
      text: "The plant flies another craft than this file (the mechanism differs): the parts do not move.",
    },
  ]);
  // a mark, not a state: it goes with a fault line too
  expect(
    liveBand({
      link: linkOf("stale", "no message for 3 s"),
      run: runOf("other", "the shape differs"),
      pose: null,
    }).map((line) => line.text),
  ).toEqual([
    "No message from the plant for 3 s.",
    "The plant flies another craft than this file (the shape differs): the parts do not move.",
  ]);
});

test("no band for the other states, and none for a run of an old link", () => {
  for (const state of ["no plant", "waiting", "running", "paused"] as const)
    expect(liveBand({ link: linkOf(state), run: same, pose: null })).toEqual(
      [],
    );
  // with no tap and with no plant the held run is of an earlier link: no match line
  const other = runOf("other", "the mechanism differs");
  expect(liveBand({ link: linkOf("no tap"), run: other, pose: null })).toEqual(
    [],
  );
  expect(
    liveBand({ link: linkOf("no plant"), run: other, pose: null }),
  ).toEqual([]);
  expect(liveBand({ link: null, run: null, pose: null })).toEqual([]);
});

test("the header has the live lines after the lines of the link, and none while the link to the server is lost", () => {
  const session = played();
  session.live.take(linkOf("stale", "no message for 4 s"), {});
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "No message from the plant for 4 s." },
  ]);
  session.lost = true;
  session.link = "closed";
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
});

test("the word of the plant for the foot line: the state word beside `link good`", () => {
  expect(plantWords({ state: "running" })).toBe("plant running");
  expect(plantWords({ state: "paused" })).toBe("plant paused");
  expect(plantWords({ state: "faulted" })).toBe("plant faulted");
  expect(plantWords({ state: "stale" })).toBe("plant stale");
  expect(plantWords({ state: "waiting" })).toBe("plant waiting");
  expect(plantWords({ state: "no plant" })).toBe("no plant");
  expect(plantWords({ state: "no tap" })).toBe("no tap");
});

test("a row of LIVE: its label and the kind of its row, though the craft has no such thing", () => {
  const live = recordedOf("live_minipoc", "live_tree", liveStep("running"));
  const both = withLive(tree, live.nodes);
  const plant = { ...NOTHING, things: ["live.plant"] };
  const row = findNode(both, "live/plant");
  expect(subjectOf(craft, both, plant, row)).toEqual({
    thing: "live.plant",
    title: "Plant",
    kind: "plant",
    inside: null,
  });
  // with no row given: the row of the thing
  expect(subjectOf(craft, both, plant, null)?.title).toBe("Plant");
  const name = "hs_plant: timing";
  const status = { ...NOTHING, things: [`live.diagnostics.${name}`] };
  expect(subjectOf(craft, both, status, null)).toEqual({
    thing: `live.diagnostics.${name}`,
    title: name,
    kind: "diagnostic",
    inside: null,
  });
  // a status row that went (a new epoch): the name of the key, the kind of its panel
  expect(subjectOf(craft, tree, status, null)).toEqual({
    thing: `live.diagnostics.${name}`,
    title: name,
    kind: "diagnostic",
    inside: null,
  });
});

test("the band reads the run only in the states of a known plant", () => {
  let reads = 0;
  const live = {
    link: linkOf("no tap"),
    pose: null,
    get run() {
      reads += 1;
      return runOf("other", "the mechanism differs");
    },
  };
  expect(liveBand(live)).toEqual([]);
  live.link = linkOf("no plant");
  expect(liveBand(live)).toEqual([]);
  expect(reads).toBe(0);
  live.link = linkOf("running");
  expect(liveBand(live)).toHaveLength(1);
  expect(reads).toBe(1);
});

test("a row of LIVE has its subject with no craft (a first load that failed): LIVE is always there", () => {
  const live = recordedOf("live_minipoc", "live_tree", liveStep("running"));
  const plant = { ...NOTHING, things: ["live.plant"] };
  expect(subjectOf(null, live.nodes, plant, null)).toEqual({
    thing: "live.plant",
    title: "Plant",
    kind: "plant",
    inside: null,
  });
  // a thing of the craft still has none with no craft
  const foil = { ...NOTHING, things: ["front_foil"] };
  expect(subjectOf(null, live.nodes, foil, null)).toBe(null);
});
