import { expect, test } from "vitest";
import { recordedOf } from "#lib/testing/record.ts";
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
