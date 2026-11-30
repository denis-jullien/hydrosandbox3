import { expect, test } from "vitest";
import type { ReferenceGroup, ReferenceMessage } from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { Layers } from "./layers.svelte.ts";

test("the defaults: loft, outlines and the grid on; lattice, frames, hinges, points and the mass marks off", () => {
  const layers = new Layers();
  expect(layers.visibleOf("grid")).toBe(true);
  expect(layers.visibleOf("loft")).toBe(true);
  expect(layers.visibleOf("outlines")).toBe(true);
  expect(layers.visibleOf("lattice")).toBe(false);
  expect(layers.visibleOf("frames")).toBe(false);
  expect(layers.visibleOf("hinges")).toBe(false);
  expect(layers.visibleOf("points")).toBe(false);
  expect(layers.visibleOf("mass")).toBe(false);
  expect(layers.visibleOf("loft", "rudder_port")).toBe(true);
  layers.set("mass", true);
  expect(layers.visibleOf("mass")).toBe(true);
});

test("the layer of a part wins over the layer of all", () => {
  const layers = new Layers();
  layers.set("lattice", true, "rudder_port");
  expect(layers.visibleOf("lattice", "rudder_port")).toBe(true);
  expect(layers.visibleOf("lattice", "front_foil")).toBe(false);
  expect(layers.visibleOf("lattice")).toBe(false);
  layers.set("loft", false);
  expect(layers.visibleOf("loft", "rudder_port")).toBe(false); // no value of the part
  layers.set("loft", true, "rudder_port");
  expect(layers.visibleOf("loft", "rudder_port")).toBe(true);
  expect(layers.visibleOf("loft", "front_foil")).toBe(false);
  expect(layers.ofPart("rudder_port")).toEqual({ loft: true, lattice: true });
  layers.clearPart("rudder_port"); // the part follows all again
  expect(layers.visibleOf("lattice", "rudder_port")).toBe(false);
  expect(layers.visibleOf("loft", "rudder_port")).toBe(false);
});

test("the layer points stays off in this plan: no point is drawn", () => {
  const layers = new Layers();
  layers.set("points", true);
  layers.set("points", true, "rudder_port");
  expect(layers.visibleOf("points")).toBe(false);
  expect(layers.visibleOf("points", "rudder_port")).toBe(false);
});

/** The recorded reference, with groups of our own. */
function referenceWith(groups: Partial<ReferenceGroup>[]): ReferenceData {
  const message = recorded().find((r) => r.message.type === "reference")!
    .message as ReferenceMessage & { groups: ReferenceGroup[] };
  const full = groups.map((g, k) => ({
    name: `g${k}`,
    layer: [],
    colour: null,
    visible: true,
    first: k,
    count: 1,
    ...g,
  }));
  return { message: { ...message, groups: full }, arrays: null, current: true };
}

test("a reference and its groups start as the message says; a choice of the person stays for the same group", () => {
  const layers = new Layers();
  layers.takeReferences(
    new Map([
      [
        "planform",
        referenceWith([
          { name: "StrutPort", visible: true },
          { name: "Hidden", visible: false },
        ]),
      ],
    ]),
  );
  expect(layers.referenceVisible("planform")).toBe(true);
  expect(layers.groupVisible("planform", "StrutPort")).toBe(true);
  expect(layers.groupVisible("planform", "Hidden")).toBe(false);
  layers.setGroup("planform", "StrutPort", false);
  layers.setReference("planform", false);
  expect(layers.groupVisible("planform", "StrutPort")).toBe(false);
  expect(layers.referenceVisible("planform")).toBe(false);
  // the reference again (a new connection), with one more group
  layers.takeReferences(
    new Map([
      [
        "planform",
        referenceWith([
          { name: "StrutPort", visible: true },
          { name: "Hidden", visible: false },
          { name: "New", visible: true },
        ]),
      ],
    ]),
  );
  expect(layers.referenceVisible("planform")).toBe(false);
  expect(layers.groupVisible("planform", "StrutPort")).toBe(false);
  expect(layers.groupVisible("planform", "New")).toBe(true);
  // a reference that goes is forgotten
  layers.takeReferences(new Map());
  expect(layers.referenceNames()).toEqual([]);
});

test("isolate is its own state: the switches stay", () => {
  const layers = new Layers();
  layers.isolate(["rudder_port"]);
  expect(layers.isolated).toEqual(["rudder_port"]);
  expect(layers.visibleOf("loft", "front_foil")).toBe(true);
  layers.showAll();
  expect(layers.isolated).toBe(null);
});

test("a new craft prunes the isolation by name: no isolated thing left ends it", () => {
  const layers = new Layers();
  layers.isolate(["rudder_port", "frames.rake_port"]);
  layers.keepIsolated(["rudder_port", "front_foil"]);
  expect(layers.isolated).toEqual(["rudder_port"]);
  layers.keepIsolated(["front_foil"]);
  expect(layers.isolated).toBe(null);
});
