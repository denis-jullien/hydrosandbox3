import { flushSync } from "svelte";
import { beforeEach, expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import type { ViewState } from "#lib/view/camera.ts";
import type { Selection } from "./selection.svelte.ts";
import { Tabs, watchActs, type TabView } from "./tabs.svelte.ts";

/** The craft messages of the record `cat`: its pieces are `front_strut` and `aft`. */
const crafts = recorded()
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft");
const KEY = "studio.tabs.tests/craft/data/guide/cat.yaml";

/** A view state that differs from another by its distance `d`. */
const viewAt = (d: number): ViewState => ({
  position: [d, 0, 0],
  target: [0, 0, 0],
  up: [0, 0, 1],
  ortho: false,
  fovDeg: 45,
  orthoHeight: 3,
  targetAt: [0.5, 0.5],
});

/** A stage with no 3-D: it keeps the view that it was given, and the list of the views that
 *  each tab entered got (null: the first view of the tab). `start`: the view at the wire
 *  (null: the first view is open). `firstFit`: the view of a tab after its first view ended
 *  (null: its first view stays open, as before the scene comes). `fit`: the first view ends at
 *  `view`. */
function fakeStage(
  start: ViewState | null,
  firstFit: ViewState | null = viewAt(-1),
): TabView & {
  entered: (ViewState | null)[];
  fit(view: ViewState): void;
} {
  let view = start;
  const entered: (ViewState | null)[] = [];
  return {
    entered,
    now: () => view,
    enter(next) {
      entered.push(next);
      view = next ?? firstFit;
    },
    fit(next) {
      view = next;
    },
  };
}

beforeEach(() => localStorage.clear());

test("a new Tabs has one tab: the craft", () => {
  const tabs = new Tabs();
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft"]);
  expect(tabs.active.id).toBe("craft");
  expect(tabs.active.use).toBe(null);
  expect(tabs.active.view).toBe(null);
});

test("open adds the tab of a piece and goes to it; a second open goes to the same tab", () => {
  const tabs = new Tabs();
  const aft = tabs.open("aft");
  expect(aft.id).toBe("piece:aft");
  expect(aft.use).toBe("aft");
  expect(tabs.active).toBe(aft);
  tabs.go("craft");
  expect(tabs.open("aft")).toBe(aft);
  expect(tabs.active).toBe(aft);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft", "piece:aft"]);
});

test("a selection, a layer switch, an isolation, a filter and an open row in one tab do not change the other", () => {
  const tabs = new Tabs();
  const craft = tabs.active;
  const aft = tabs.open("aft");
  aft.selection.select(["piece.aft.rudder"], "tree");
  aft.layers.set("lattice", true);
  aft.layers.isolate(["piece.aft.rudder"]);
  aft.filter = "rud";
  aft.treeOpen.set("piece/aft/parts", true);
  aft.text.goToSelected();
  expect(craft.selection.things).toEqual([]);
  expect(craft.layers.visibleOf("lattice")).toBe(false);
  expect(craft.layers.isolated).toBe(null);
  expect(craft.filter).toBe("");
  expect(craft.treeOpen.open.has("piece/aft/parts")).toBe(false);
  expect(craft.text.open).toBe(false);
  // and the other way
  tabs.go("craft");
  craft.selection.select(["front_foil"], "view");
  craft.layers.set("loft", false);
  expect(aft.selection.things).toEqual(["piece.aft.rudder"]);
  expect(aft.layers.visibleOf("loft")).toBe(true);
  expect(aft.filter).toBe("rud");
});

test("go keeps the view of the tab that it leaves and gives the stage the view of the tab that it enters; a tab with no view gets its first view", () => {
  const tabs = new Tabs();
  const stage = fakeStage(viewAt(5));
  tabs.wire(stage);
  tabs.open("aft");
  expect(tabs.list[0].view).toEqual(viewAt(5)); // the craft tab was left at 5
  expect(stage.entered).toEqual([null]); // aft had no view: its first view
  tabs.go("craft");
  expect(tabs.list[1].view).toEqual(viewAt(-1)); // aft was left at its first fit
  expect(stage.entered.at(-1)).toEqual(viewAt(5));
  tabs.go("piece:aft");
  expect(stage.entered.at(-1)).toEqual(viewAt(-1));
  // a go to the tab that is active, or to no tab, does nothing
  const count = stage.entered.length;
  tabs.go("piece:aft");
  tabs.go("piece:nothing");
  expect(stage.entered.length).toBe(count);
});

test("a tab that is left before its first view ended keeps no view: it gets its first view again, not a camera that was never fitted", () => {
  // a reload with a kept active piece tab, before the scene comes
  localStorage.setItem(
    KEY,
    JSON.stringify({ open: ["aft"], active: "piece:aft" }),
  );
  const tabs = new Tabs();
  const stage = fakeStage(null, null);
  tabs.wire(stage);
  tabs.remember(KEY);
  expect(tabs.active.id).toBe("piece:aft");
  expect(tabs.list[0].view).toBe(null); // the craft tab was left before its first fit
  tabs.go("craft");
  expect(stage.entered).toEqual([null, null]);
  // a tab opened before the scene comes: the same
  tabs.open("front_strut");
  stage.fit(viewAt(3)); // the first view of front_strut ends
  tabs.go("craft");
  expect(tabs.list[0].view).toBe(null);
  expect(tabs.list[2].view).toEqual(viewAt(3));
  expect(stage.entered.at(-1)).toBe(null);
});

test("another top file: each tab that stays gets the first view of the new craft, not a camera of the last one", () => {
  const tabs = new Tabs();
  tabs.remember(KEY);
  const stage = fakeStage(viewAt(5));
  tabs.wire(stage);
  tabs.open("aft"); // the craft tab keeps the view 5 of the craft of KEY
  expect(tabs.list[0].view).toEqual(viewAt(5));
  tabs.remember("studio.tabs.vessels/minipoc/minipoc.yaml");
  expect(tabs.active.id).toBe("craft");
  expect(stage.entered.at(-1)).toBe(null);
  expect(tabs.active.view).toBe(null);
});

test("go with no stage (the 3-D view did not start) changes the tab and keeps no view", () => {
  const tabs = new Tabs();
  tabs.open("aft");
  tabs.go("craft");
  expect(tabs.active.id).toBe("craft");
  expect(tabs.list.map((tab) => tab.view)).toEqual([null, null]);
});

test("close of the active tab goes to the craft tab; close of the craft tab does nothing", () => {
  const tabs = new Tabs();
  const stage = fakeStage(viewAt(5));
  tabs.wire(stage);
  tabs.open("aft");
  tabs.open("front_strut");
  tabs.close("piece:front_strut");
  expect(tabs.active.id).toBe("craft");
  expect(stage.entered.at(-1)).toEqual(viewAt(5));
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft", "piece:aft"]);
  tabs.close("craft");
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft", "piece:aft"]);
  // close of a tab that is not active: the active tab stays
  tabs.go("craft");
  tabs.close("piece:aft");
  expect(tabs.active.id).toBe("craft");
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft"]);
});

test("keepPieces closes each tab whose piece went, gives their names, and keeps the state of the other tabs", () => {
  const tabs = new Tabs();
  const craft = tabs.active;
  craft.selection.select(["front_foil"], "tree");
  const strut = tabs.open("front_strut");
  strut.selection.select(["piece.front_strut.front_strut"], "view");
  strut.layers.set("lattice", true);
  tabs.open("aft");
  expect(tabs.keepPieces(["front_strut"])).toEqual(["aft"]);
  expect(tabs.list.map((tab) => tab.id)).toEqual([
    "craft",
    "piece:front_strut",
  ]);
  expect(tabs.active).toBe(craft); // aft was active: the craft tab
  expect(tabs.list[1]).toBe(strut);
  expect(strut.selection.things).toEqual(["piece.front_strut.front_strut"]);
  expect(strut.layers.visibleOf("lattice")).toBe(true);
  expect(craft.selection.things).toEqual(["front_foil"]);
  expect(tabs.keepPieces(new Set(["front_strut"]))).toEqual([]);
});

test("a new craft keeps in each tab the selection and the isolation that it still has, and closes the tabs of the pieces that went", () => {
  const tabs = new Tabs();
  const craft = tabs.active;
  craft.selection.select(["rudder_port", "gone"], "tree");
  craft.layers.isolate(["rudder_port", "gone"]);
  const aft = tabs.open("aft");
  aft.selection.select(["piece.aft.rudder", "piece.aft.gone"], "tree");
  aft.layers.isolate(["piece.aft.gone"]);
  tabs.open("old");
  expect(tabs.take(crafts[1])).toEqual(["old"]);
  expect(craft.selection.things).toEqual(["rudder_port"]);
  expect(craft.layers.isolated).toEqual(["rudder_port"]);
  expect(aft.selection.things).toEqual(["piece.aft.rudder"]);
  expect(aft.layers.isolated).toBe(null);
  // the open rows of each tab follow its own tree
  expect(craft.treeOpen.open.has("s/craft")).toBe(true);
  expect(
    [...aft.treeOpen.open].every((id) => id.startsWith("piece/aft/")),
  ).toBe(true);
  expect(aft.treeOpen.open.size).toBeGreaterThan(0);
  // a tab opened after the craft takes its tree at once
  const strut = tabs.open("front_strut");
  expect(strut.treeOpen.open.size).toBeGreaterThan(0);
});

test("a craft with an error of the text closes no tab and writes nothing; the next craft with no error closes the tab whose piece went, and says it one time", () => {
  const tabs = new Tabs();
  tabs.remember(KEY);
  tabs.take(crafts[1]);
  const aft = tabs.open("aft");
  aft.selection.select(["piece.aft.rudder"], "tree");
  const stored = localStorage.getItem(KEY);
  // a YAML error in the top file: the message has no piece
  const error = {
    kind: "yaml",
    message: "a test error",
    file: "cat.yaml",
    line: 3,
    column: 1,
    path: [],
    group: null,
  };
  const broken: CraftMessage = { ...crafts[1], errors: [error], pieces: [] };
  expect(tabs.take(broken)).toEqual([]);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft", "piece:aft"]);
  expect(tabs.active).toBe(aft);
  expect(aft.selection.things).toEqual(["piece.aft.rudder"]); // kept for its piece
  expect(localStorage.getItem(KEY)).toBe(stored);
  expect(tabs.gone).toEqual([]);
  // the text is fixed: the piece is back, the tab stays
  expect(tabs.take(crafts[1])).toEqual([]);
  expect(aft.selection.things).toEqual(["piece.aft.rudder"]);
  // a text with no error and no piece `aft`: the tab closes, the foot says it one time
  const noAft: CraftMessage = {
    ...crafts[1],
    pieces: crafts[1].pieces.filter((p) => p.use !== "aft"),
  };
  expect(tabs.take(noAft)).toEqual(["aft"]);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft"]);
  expect(tabs.gone).toEqual(["aft"]);
  tabs.take(noAft); // a later craft does not say it again, nor drop it
  expect(tabs.gone).toEqual(["aft"]);
  tabs.forgetGone();
  expect(tabs.gone).toEqual([]);
  expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual({
    open: [],
    active: "craft",
  });
});

test("a craft whose text is good but whose build or mesh failed closes no tab: only a craft with no error at all prunes the tabs (P16, P26)", () => {
  const tabs = new Tabs();
  tabs.take(crafts[1]);
  tabs.open("aft");
  // the text has no error; the error of the message is the failure of the build or the mesh
  const failure = {
    kind: "MeshError",
    message: "a test failure of the mesh",
    file: null,
    line: null,
    column: null,
    path: [],
    group: "mesh",
  };
  const failed: CraftMessage = {
    ...crafts[1],
    errors: [failure],
    pieces: crafts[1].pieces.filter((p) => p.use !== "aft"),
  };
  expect(tabs.take(failed)).toEqual([]);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft", "piece:aft"]);
  expect(tabs.gone).toEqual([]);
});

test("the list of open tabs and the active one come back with the same key; a stored piece that the craft does not have is dropped", () => {
  const first = new Tabs();
  first.remember(KEY);
  first.open("aft");
  first.open("gone");
  first.open("front_strut");
  first.go("piece:aft");
  first.active.selection.select(["piece.aft.rudder"], "tree");
  expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual({
    open: ["aft", "gone", "front_strut"],
    active: "piece:aft",
  });
  const again = new Tabs();
  expect(again.list.map((tab) => tab.id)).toEqual(["craft"]); // no key yet
  again.remember(KEY);
  expect(again.list.map((tab) => tab.id)).toEqual([
    "craft",
    "piece:aft",
    "piece:gone",
    "piece:front_strut",
  ]);
  expect(again.active.id).toBe("piece:aft");
  expect(again.active.selection.things).toEqual([]); // only the list is kept
  expect(again.take(crafts[0])).toEqual(["gone"]);
  expect(JSON.parse(localStorage.getItem(KEY)!)).toEqual({
    open: ["aft", "front_strut"],
    active: "piece:aft",
  });
  // the same key again (a new session message of the same top file) changes nothing
  again.remember(KEY);
  expect(again.list).toHaveLength(3);
});

test("another top file has its own list; the tabs of the last one stay in its key", () => {
  const other = "studio.tabs.vessels/minipoc/minipoc.yaml";
  localStorage.setItem(other, JSON.stringify({ open: [], active: "craft" }));
  const tabs = new Tabs();
  tabs.remember(KEY);
  tabs.take(crafts[0]);
  tabs.open("aft");
  tabs.remember(other);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft"]);
  expect(tabs.active.id).toBe("craft");
  expect(JSON.parse(localStorage.getItem(KEY)!).open).toEqual(["aft"]);
  // a tab of the new key does not take the craft of the last key: it waits for its own
  const aft = tabs.open("aft");
  expect(aft.treeOpen.open.size).toBe(0);
});

test("a stored value of a wrong form is not used", () => {
  localStorage.setItem(KEY, JSON.stringify({ open: "aft", active: 3 }));
  const tabs = new Tabs();
  tabs.remember(KEY);
  expect(tabs.list.map((tab) => tab.id)).toEqual(["craft"]);
  localStorage.setItem(KEY, "{not json");
  const other = new Tabs();
  other.remember(KEY);
  expect(other.list.map((tab) => tab.id)).toEqual(["craft"]);
});

// A consumer reads the selection of the active tab at the time of use. A consumer that kept the
// selection of the first tab (`const selection = tabs.active.selection` at its start) does not
// see the select in the piece tab below: this test fails for it. A consumer that took the
// change of tab as an act of the person fails too.
test("a consumer of the active selection follows a change of tab; a change of tab is not an act of the person", () => {
  const tabs = new Tabs();
  const acts: string[][] = [];
  const shown: (readonly string[])[] = [];
  const stop = $effect.root(() => {
    watchActs(
      () => tabs.active.selection,
      (selection: Selection) => acts.push([...selection.things]),
    );
    const things = $derived(tabs.active.selection.things);
    $effect(() => {
      shown.push(things);
    });
  });
  flushSync();
  tabs.active.selection.select(["front_foil"], "view");
  flushSync();
  expect(acts).toEqual([["front_foil"]]);
  tabs.open("aft");
  flushSync();
  expect(acts).toHaveLength(1); // the change of tab is not an act
  tabs.active.selection.select(["piece.aft.rudder"], "tree");
  tabs.active.selection.select(["piece.aft.yaw"], "tree");
  flushSync();
  expect(acts.at(-1)).toEqual(["piece.aft.yaw"]);
  tabs.go("craft");
  flushSync();
  expect(acts).toHaveLength(2);
  expect(shown.map((things) => [...things])).toEqual([
    [],
    ["front_foil"],
    [],
    ["piece.aft.yaw"],
    ["front_foil"],
  ]);
  stop();
});

test("a reference is on at the start in the craft tab and off at the start in a piece tab (design 6.2)", () => {
  const record = recorded();
  const reference = record.find((r) => r.message.type === "reference")!;
  const references = new Map([
    [
      "planform",
      {
        message: reference.message as never,
        arrays: null,
        current: true,
      },
    ],
  ]);
  const tabs = new Tabs();
  const craft = tabs.active;
  const piece = tabs.open("aft");
  // before the tab takes the references: the same default (one place, Layers)
  expect(craft.layers.referenceVisible("planform")).toBe(true);
  expect(piece.layers.referenceVisible("planform")).toBe(false);
  for (const tab of [craft, piece]) tab.layers.takeReferences(references);
  expect(craft.layers.referenceVisible("planform")).toBe(true);
  expect(piece.layers.referenceVisible("planform")).toBe(false);
});
