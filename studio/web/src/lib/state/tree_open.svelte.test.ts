import { expect, test } from "vitest";
import { liveStep, recordedOf } from "#lib/testing/record.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

const tree = recordedOf("minipoc", "tree").nodes;

test("a row that the person closed stays closed at a new tree; the rows above a row open", () => {
  const rows = new TreeOpen();
  rows.take(tree);
  expect([...rows.open].sort()).toEqual([
    "foils",
    "s/craft",
    "s/results",
    "s/solve",
    "s/sources",
  ]);
  rows.set("foils", false);
  rows.take(tree);
  expect(rows.open.has("foils")).toBe(false);
  // a row that must show: the rows above it open, the others stay
  rows.above(tree, "joints/rake_port");
  expect([...rows.open].sort()).toEqual([
    "joints",
    "joints/yaw_port",
    "s/craft",
    "s/results",
    "s/solve",
    "s/sources",
  ]);
  const same = rows.open;
  rows.above(tree, "joints/rake_port"); // all open: no new set
  expect(rows.open).toBe(same);
  rows.set("joints/yaw_port", false);
  expect(rows.open.has("joints/yaw_port")).toBe(false);
});

test("a row of LIVE with rows below it opens when it first comes; after that the choice of the person stays", () => {
  const rows = new TreeOpen();
  rows.take(tree);
  const alone = recordedOf("live_minipoc", "live_tree", liveStep("no plant"));
  rows.takeLive(alone.nodes);
  expect(rows.open.has("s/live")).toBe(true);
  // the rows Diagnostics and Plots come later: each opens when it first comes
  const running = recordedOf("live_minipoc", "live_tree", liveStep("running"));
  rows.takeLive(running.nodes);
  expect(rows.open.has("live/diagnostics")).toBe(true);
  expect(rows.open.has("live/plots")).toBe(true);
  rows.set("live/diagnostics", false);
  rows.set("s/live", false);
  rows.takeLive(running.nodes);
  rows.take(tree);
  expect(rows.open.has("live/diagnostics")).toBe(false);
  expect(rows.open.has("s/live")).toBe(false);
  // the same rows again give no new set
  const same = rows.open;
  rows.takeLive(running.nodes);
  expect(rows.open).toBe(same);
});

test("rows of LIVE that came before the first tree of the craft stay open at that first tree", () => {
  const rows = new TreeOpen();
  // a first load that fails: the rows of LIVE come first
  rows.takeLive(
    recordedOf("live_minipoc", "live_tree", liveStep("running")).nodes,
  );
  rows.take(tree);
  for (const id of ["s/live", "live/diagnostics", "live/plots", "s/craft"])
    expect(rows.open.has(id), id).toBe(true);
});
