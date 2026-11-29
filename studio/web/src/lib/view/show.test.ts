import { expect, test } from "vitest";
import { Color } from "three/webgpu";
import { Link } from "#lib/link/client.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import { CraftView } from "./craft.ts";
import { SceneMarks } from "./marks.ts";
import { applyShown, DIM, shownParts } from "./show.ts";

/** A view and its marks synced on the whole record, with layers that follow its references. */
function drawn() {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  sockets.made[0].play(recorded());
  const view = new CraftView();
  view.sync(session.scene, session.parts, session.references);
  const marks = new SceneMarks();
  marks.sync(session.scene);
  const layers = new Layers();
  layers.takeReferences(session.references);
  const apply = (selected: string[] = []) =>
    applyShown(view, marks, session.scene, layers, selected);
  return { session, view, marks, layers, apply };
}

test("the defaults: lofts and outlines shown, lattice, frames and hinges hidden, the reference shown", () => {
  const { view, marks, apply } = drawn();
  expect(apply()).toBe(true);
  for (const objects of view.parts.values()) {
    expect(objects.loft.visible).toBe(true);
    expect(objects.outlines.visible).toBe(true);
    expect(objects.lattice.visible).toBe(false);
  }
  for (const lines of marks.frames.values()) expect(lines.visible).toBe(false);
  for (const lines of marks.hinges.values()) expect(lines.visible).toBe(false);
  const planform = view.references.get("planform")!;
  expect(planform.get("front_foil_planform")!.visible).toBe(true);
  expect(apply()).toBe(false); // no change: no frame
});

test("the layer state owns the visible flags: the lattice of a part shows after the switch of all or of the part", () => {
  const { view, layers, marks, apply } = drawn();
  layers.set("lattice", true, "rudder_port");
  apply();
  expect(view.parts.get("rudder_port")!.lattice.visible).toBe(true);
  expect(view.parts.get("front_foil")!.lattice.visible).toBe(false);
  layers.set("lattice", true);
  layers.set("frames", true);
  layers.set("hinges", true);
  apply();
  for (const objects of view.parts.values())
    expect(objects.lattice.visible).toBe(true);
  for (const lines of marks.frames.values()) expect(lines.visible).toBe(true);
  expect(marks.hinges.get("front_foil")!.visible).toBe(true);
});

test("a hidden group or a hidden reference hides its meshes", () => {
  const { view, layers, apply } = drawn();
  const mesh = view.references.get("planform")!.get("front_foil_planform")!;
  layers.setGroup("planform", "front_foil_planform", false);
  apply();
  expect(mesh.visible).toBe(false);
  layers.setGroup("planform", "front_foil_planform", true);
  layers.setReference("planform", false);
  apply();
  expect(mesh.visible).toBe(false);
});

test("isolate shows only the isolated parts; a frame isolates the parts that it carries", () => {
  const { session, view, layers, apply } = drawn();
  layers.isolate(["rudder_port"]);
  apply();
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(name === "rudder_port");
  expect(
    view.references.get("planform")!.get("front_foil_planform")!.visible,
  ).toBe(false);
  expect([...shownParts(session.scene, ["frames.rake_port"])!].sort()).toEqual([
    "elevator_port",
    "rudder_port",
  ]);
  layers.showAll();
  apply();
  for (const objects of view.parts.values())
    expect(objects.loft.visible).toBe(true);
});

test("a selection keeps the colour of the selected parts and draws the others darker", () => {
  const { view, apply } = drawn();
  const colourOf = (name: string) =>
    view.parts.get(name)!.loft.material.color.getHex();
  const base = {
    rudder: colourOf("rudder_port"),
    foil: colourOf("front_foil"),
  };
  expect(apply(["rudder_port"])).toBe(true);
  expect(colourOf("rudder_port")).toBe(base.rudder);
  expect(colourOf("front_foil")).toBe(
    new Color(base.foil).multiplyScalar(DIM).getHex(),
  );
  expect(
    view.parts.get("rudder_port")!.loft.material.emissive.getHex(),
  ).not.toBe(0);
  apply([]);
  expect(colourOf("front_foil")).toBe(base.foil);
  expect(view.parts.get("rudder_port")!.loft.material.emissive.getHex()).toBe(
    0,
  );
});
