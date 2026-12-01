import { expect, test } from "vitest";
import type { CraftMessage, Piece } from "#lib/link/protocol.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import {
  absentWords,
  asWrittenWords,
  copiesOf,
  faultTabOf,
  filesOfPiece,
  finalOf,
  goneWords,
  headingOf,
  hitOfTab,
  openWords,
  pieceCraft,
  pieceNamed,
  pieceOf,
  pieceRowOf,
  samePaths,
  tabDomId,
  worseOf,
  writtenOf,
} from "./tabs.ts";
import { crumbLinks, findNode } from "./tree.ts";

const { session, craft } = recordedCraft("cat_mass");
const aft = pieceNamed(craft, "aft")!;
const things = (list: string[]) => ({ things: list });
const row = (id: string) => findNode(craft.tree, id);

test("the piece of a selection: a piece row, a port copy, a part of the top file and a group", () => {
  // a piece row (the selection is empty): the piece of the things of its rows
  expect(pieceOf(craft, things([]), row("parts/aft"))).toBe("aft");
  expect(pieceOf(craft, things([]), row("parts/front_strut"))).toBe(
    "front_strut",
  );
  // a port copy, a frame of a copy, a point mass of a piece
  expect(pieceOf(craft, things(["rudder_port"]))).toBe("aft");
  expect(pieceOf(craft, things(["frames.yaw_port"]))).toBe("aft");
  expect(pieceOf(craft, things(["rudder_mass_stbd"]))).toBe("aft");
  // a part of the top file, a key of the top file
  expect(pieceOf(craft, things(["front_foil"]))).toBe(null);
  expect(pieceOf(craft, things(["top.body"]))).toBe(null);
  // a group row and a part row with nothing selected: no piece row
  expect(pieceOf(craft, things([]), row("parts"))).toBe(null);
  expect(pieceOf(craft, things([]), row("parts/front_foil"))).toBe(null);
  expect(pieceOf(craft, things([]), null)).toBe(null);
  // a thing comes before the row
  expect(pieceOf(craft, things(["front_foil"]), row("parts/aft"))).toBe(null);
  expect(pieceOf(null, things(["rudder_port"]))).toBe(null);
});

test("a craft whose message has no piece: no thing opens a tab, also a thing that names one", () => {
  const none: CraftMessage = { ...craft, pieces: [] };
  expect(none.things["rudder_port"].piece).toBe("aft");
  expect(pieceOf(none, things(["rudder_port"]))).toBe(null);
  expect(pieceOf(none, things([]), row("parts/aft"))).toBe(null);
  expect(pieceNamed(none, "aft")).toBe(null);
});

test("the written thing of a final name, and the copy as written of a written thing, on cat_mass", () => {
  expect(writtenOf(aft, "rudder_port")).toBe("piece.aft.rudder");
  expect(writtenOf(aft, "rudder_stbd")).toBe("piece.aft.rudder");
  expect(writtenOf(aft, "frames.yaw_port")).toBe("piece.aft.frames.yaw");
  // a servo and a frame have the same final name: the id tells them apart
  expect(writtenOf(aft, "yaw_port")).toBe("piece.aft.yaw");
  expect(writtenOf(aft, "front_foil")).toBe(null);
  expect(writtenOf(aft, "front_strut_port")).toBe(null);
  expect(finalOf(aft, "piece.aft.rudder")).toBe("rudder_stbd");
  expect(finalOf(aft, "piece.aft.frames.rake")).toBe("frames.rake_stbd");
  expect(finalOf(aft, "piece.aft.gone")).toBe(null);
  expect(copiesOf(aft, "piece.aft.rudder")).toEqual([
    { name: "rudder_stbd", thing: "rudder_stbd" },
    { name: "rudder_port", thing: "rudder_port" },
  ]);
  expect(copiesOf(aft, "piece.aft.frames.yaw")).toEqual([
    { name: "yaw_stbd", thing: "frames.yaw_stbd" },
    { name: "yaw_port", thing: "frames.yaw_port" },
  ]);
});

test("a piece in the form of the craft: its tree, its things with the keys of the copy as written, and the checks of that copy", () => {
  const shown = pieceCraft(craft, aft);
  expect(shown.tree).toEqual(aft.tree); // no worse mark on cat_mass
  expect(Object.keys(shown.things).sort()).toEqual(
    Object.keys(aft.things).sort(),
  );
  expect(shown.things["piece.aft.rudder"].keys).toEqual(
    craft.things["rudder_stbd"].keys,
  );
  expect(shown.things["piece.aft.rudder"].kind).toBe("part");
  // the checks of the copy as written, on the thing of the piece; none of the port copy
  const checked = new Set(shown.checks.map((check) => check.thing));
  expect([...checked].sort()).toEqual([
    "piece.aft.elevator",
    "piece.aft.rudder",
  ]);
  expect(shown.checks.length).toBe(
    craft.checks.filter((c) =>
      ["rudder_stbd", "elevator_stbd"].includes(c.thing!),
    ).length,
  );
  // the places and the errors stay those of the craft
  expect(shown.places).toBe(craft.places);
  expect(shown.errors).toBe(craft.errors);
  // the thing of the values: its rows are its keys; with no file, the piece file
  const strut = pieceCraft(craft, pieceNamed(craft, "front_strut")!);
  const values = strut.things["piece.front_strut.top.values"];
  expect(values.file).toBe("front_strut.yaml");
  expect(values.keys.map((k) => k.key)).toEqual(["z_foil_m"]);
});

test("a worse mark of another copy: the row shows it, and the card says which copy, with its thing", () => {
  const node = findNode(aft.tree, "piece/aft/parts/rudder")!;
  const marked: Piece = {
    ...aft,
    marks: {
      [node.id]: { mark: "busy", worse: { copy: "port", mark: "fault" } },
    },
  };
  const shown = pieceCraft(craft, marked);
  expect(findNode(shown.tree, node.id)!.mark).toBe("fault");
  expect(worseOf(marked, craft, node)).toEqual({
    copy: "port",
    thing: "rudder_port",
    words: "The port copy: fault.",
  });
  expect(worseOf(aft, craft, node)).toBe(null);
});

test("the files of a piece tab: the files of the piece, the piece file first, no file of the top", () => {
  const files = filesOfPiece(session.files, aft).map((file) => file.path);
  expect(files).toEqual([
    "aft_mass.yaml",
    "aft.yaml",
    "rudder.stations.csv",
    "elevator.stations.csv",
  ]);
  expect(files).not.toContain("cat.yaml");
});

test("a fault of the text goes to the active piece tab when its file is of the piece, else to the craft tab", () => {
  expect(faultTabOf("aft.yaml", aft)).toBe("aft");
  expect(faultTabOf("rudder.stations.csv", aft)).toBe("aft");
  expect(faultTabOf("cat.yaml", aft)).toBe(null);
  expect(faultTabOf(null, aft)).toBe(null);
  expect(faultTabOf("aft.yaml", null)).toBe(null);
});

test("the words of a tab", () => {
  expect(goneWords("aft")).toBe("the piece 'aft' is no longer in the craft");
  expect(absentWords("aft")).toBe("The piece 'aft' is not in the craft now.");
  expect(asWrittenWords("aft")).toBe("piece aft, as written");
  expect(openWords("aft")).toBe("Open aft in a tab");
});

test("a click in the view of a piece tab selects the thing of the piece, or nothing for a thing of another piece", () => {
  const part = { kind: "part", name: "rudder_port" };
  expect(hitOfTab(null, part)).toBe(part);
  expect(hitOfTab(aft, part)).toEqual({
    kind: "part",
    name: "piece.aft.rudder",
  });
  expect(hitOfTab(aft, { kind: "mark", name: "rudder_mass_stbd" })).toEqual({
    kind: "mark",
    name: "piece.aft.rudder_mass",
  });
  expect(hitOfTab(aft, { kind: "part", name: "front_foil" })).toBe("outside");
  expect(hitOfTab(aft, { kind: "mark", name: "top.body" })).toBe("outside");
  const reference = { kind: "reference", name: "planform" };
  expect(hitOfTab(aft, reference)).toBe(reference);
  expect(hitOfTab(aft, null)).toBe(null);
});

test("the piece row of a piece in the tree of the craft, and the crumb of a piece tab", () => {
  expect(pieceRowOf(craft, craft.tree, "aft")?.id).toBe("parts/aft");
  expect(pieceRowOf(craft, craft.tree, "front_strut")?.id).toBe(
    "parts/front_strut",
  );
  expect(pieceRowOf(craft, craft.tree, "gone")).toBe(null);
  const shown = pieceCraft(craft, aft);
  expect(
    crumbLinks(shown.tree, "piece/aft/parts/rudder").map((s) => s.label),
  ).toEqual(["Piece", "Parts", "rudder"]);
});

test("the heading of the page, the id of the element of a tab, and two lists of paths", () => {
  expect(headingOf("cat_mass", null)).toBe("cat_mass");
  expect(headingOf("cat_mass", "aft")).toBe("cat_mass – piece aft");
  expect(tabDomId("craft")).toBe("tab-craft");
  expect(tabDomId("piece:aft")).toBe("tab-piece%3Aaft");
  expect(samePaths(["a.yaml", "b.csv"], ["a.yaml", "b.csv"])).toBe(true);
  expect(samePaths(["a.yaml", "b.csv"], ["b.csv", "a.yaml"])).toBe(false);
  expect(samePaths(["a.yaml"], ["a.yaml", "b.csv"])).toBe(false);
  expect(samePaths([], [])).toBe(true);
});
