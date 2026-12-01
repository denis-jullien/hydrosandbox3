import { expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

const crafts = recorded()
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft");

test("a row that the person closed stays closed at a new tree; the rows above a row open", () => {
  const rows = new TreeOpen();
  rows.take(crafts[0].tree, true);
  expect([...rows.open].sort()).toEqual(["parts", "s/craft", "s/sources"]);
  rows.set("parts", false);
  rows.take(crafts[1].tree, true);
  expect(rows.open.has("parts")).toBe(false);
  // a row that must show: the rows above it open, the others stay
  rows.above(crafts[1].tree, "parts/aft/rudder_port");
  expect([...rows.open].sort()).toEqual([
    "parts",
    "parts/aft",
    "s/craft",
    "s/sources",
  ]);
  const same = rows.open;
  rows.above(crafts[1].tree, "parts/aft/rudder_port"); // all open: no new set
  expect(rows.open).toBe(same);
  rows.set("parts/aft", false);
  expect(rows.open.has("parts/aft")).toBe(false);
});
