import { expect, test } from "vitest";
import { Color } from "three/webgpu";
import { drawn, craftSceneOf } from "#lib/testing/drawn.ts";
import {
  DIM,
  LATTICE_INK,
  SELECTED_REFERENCE,
  meshFailed,
  outlinedOf,
  shownOf,
} from "./show.ts";
import { BODY, type ReferenceGroup } from "#lib/link/protocol.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { madeLatticesOf, madeReference, madeSolve } from "#lib/testing/made.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { MARK_COLOURS } from "./mass_marks.ts";
import { FAINT_OPACITY, FAINT_OUTLINE, LATTICE_BIAS } from "./parts.ts";
import { viewedThings } from "./sets.ts";

/** The MiniPOC drawn with its mesh (a lattice for each part but the pods) and a read
 *  reference `planform` (default: one group `front_foil_planform`). */
const minipoc = (
  groups: Partial<ReferenceGroup>[] = [
    { name: "front_foil_planform", first: 0, count: 4 },
  ],
) =>
  drawn("minipoc", [
    ...madeLatticesOf("minipoc"),
    madeReference("planform", groups),
  ]);

test("the defaults: lofts and outlines shown, lattice, frames and hinges hidden, the reference shown", () => {
  const { view, marks, apply } = minipoc();
  expect(apply()).toBe(true);
  for (const objects of view.parts.values()) {
    expect(objects.loft.visible).toBe(true);
    // a pod has no outline of a station: nothing to show
    expect(objects.outlines.visible).toBe(
      objects.outlines.geometry.instanceCount > 0,
    );
    expect(objects.lattice?.visible ?? false).toBe(false);
  }
  for (const lines of marks.frames.values()) expect(lines.visible).toBe(false);
  for (const lines of marks.hinges.values()) expect(lines.visible).toBe(false);
  const planform = view.references.get("planform")!;
  expect(planform.get("front_foil_planform")!.visible).toBe(true);
  expect(apply()).toBe(false); // no change: no frame
});

test("the layer state owns the visible flags: the lattice of a part shows after the switch of all or of the part", () => {
  const { view, layers, marks, apply } = minipoc();
  layers.set("lattice", true, "rudder_port");
  apply();
  expect(view.parts.get("rudder_port")!.lattice!.visible).toBe(true);
  expect(view.parts.get("front_foil")!.lattice!.visible).toBe(false);
  layers.set("lattice", true);
  layers.set("frames", true);
  layers.set("hinges", true);
  apply();
  for (const objects of view.parts.values())
    if (objects.lattice !== null) expect(objects.lattice.visible).toBe(true);
  for (const lines of marks.frames.values()) expect(lines.visible).toBe(true);
  expect(marks.hinges.get("front_foil")!.visible).toBe(true);
});

test("no lattice shows while the mesh of the picture shown failed: the lattices of the last good mesh are of an older shape", () => {
  const { view, layers, apply } = minipoc();
  layers.set("lattice", true);
  const failed = madeSolve([], 3);
  failed.mesh = {
    state: "failed",
    changed: [],
    message: "a declared end is far",
  };
  expect(meshFailed(failed, 3)).toBe(true);
  expect(meshFailed(failed, 4)).toBe(false); // a solve of an older picture
  expect(meshFailed(madeSolve([], 3), 3)).toBe(false);
  expect(meshFailed(null, 3)).toBe(false);
  // also with Mesh selected (it shows each lattice) and with the layer on
  apply([], { mesh: true, noMesh: true });
  for (const objects of view.parts.values())
    expect(objects.lattice?.visible ?? false).toBe(false);
  apply([], { mesh: true });
  expect(view.parts.get("front_foil")!.lattice!.visible).toBe(true);
});

test("a hidden group or a hidden reference hides its meshes", () => {
  const { view, layers, apply } = minipoc();
  const mesh = view.references.get("planform")!.get("front_foil_planform")!;
  layers.setGroup("planform", "front_foil_planform", false);
  apply();
  expect(mesh.visible).toBe(false);
  layers.setGroup("planform", "front_foil_planform", true);
  layers.setReference("planform", false);
  apply();
  expect(mesh.visible).toBe(false);
});

test("isolate shows only the isolated parts; a frame isolates the parts on it and on its child frames; the marks follow", () => {
  const { view, marks, layers, apply } = minipoc();
  layers.isolate(["rudder_port"]);
  apply();
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(name === "rudder_port");
  expect(
    view.references.get("planform")!.get("front_foil_planform")!.visible,
  ).toBe(false);
  layers.set("frames", true);
  layers.set("hinges", true);
  layers.isolate(["frames.yaw_port"]); // rudder_port and elevator_port are on its child rake_port
  apply();
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(
      name === "rudder_port" || name === "elevator_port",
    );
  for (const [name, mark] of marks.frames)
    expect(mark.visible).toBe(name === "yaw_port" || name === "rake_port");
  expect(marks.hinges.get("front_foil")!.visible).toBe(false); // its part is hidden
  layers.showAll();
  apply();
  for (const objects of view.parts.values())
    expect(objects.loft.visible).toBe(true);
  for (const mark of marks.frames.values()) expect(mark.visible).toBe(true);
});

test("a selection keeps the colour of the selected parts and draws the others a little darker", () => {
  const { view, apply } = minipoc();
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
  // the outline is the main mark (outline.ts): no tint
  expect(view.parts.get("rudder_port")!.loft.material.emissive.getHex()).toBe(
    0,
  );
  apply([]);
  expect(colourOf("front_foil")).toBe(base.foil);
});

test("a selected frame marks the parts that it carries and shows its own mark", () => {
  const { view, marks, apply } = minipoc();
  const colourOf = (name: string) =>
    view.parts.get(name)!.loft.material.color.getHex();
  const foil = colourOf("front_foil");
  const rudder = colourOf("rudder_port");
  apply(["frames.yaw_port"]); // the frames layer is off
  expect(colourOf("rudder_port")).toBe(rudder);
  expect(colourOf("front_foil")).toBe(
    new Color(foil).multiplyScalar(DIM).getHex(),
  );
  expect(marks.frames.get("yaw_port")!.visible).toBe(true);
  expect(marks.frames.get("rake_port")!.visible).toBe(false);
});

test("a selected reference dims no part and is drawn in the colour of the selection", () => {
  const { view, apply } = minipoc();
  const mesh = view.references.get("planform")!.get("front_foil_planform")!;
  const ghost = () => mesh.material[0];
  const before = ghost().color.getHex();
  const foil = view.parts.get("front_foil")!.loft.material.color.getHex();
  apply(["references.planform"]);
  expect(view.parts.get("front_foil")!.loft.material.color.getHex()).toBe(foil);
  expect(ghost().color.getHex()).toBe(new Color(SELECTED_REFERENCE).getHex());
  apply([]);
  expect(ghost().color.getHex()).toBe(before);
});

test("a flap shows its own hinge line, also with the hinges layer off, and its foil is not dimmed or outlined; an actuator with what it moves marks that as its selection does", () => {
  const { session, view, marks, layers, apply } = minipoc();
  const colourOf = (name: string) =>
    view.parts.get(name)!.loft.material.color.getHex();
  const foil = colourOf("front_foil");
  const rudder = colourOf("rudder_port");
  apply(["flaps.flap_port"]);
  expect(colourOf("front_foil")).toBe(foil);
  expect(colourOf("rudder_port")).toBe(
    new Color(rudder).multiplyScalar(DIM).getHex(),
  );
  // the foil of a selected flap has no outline: the flap is not the whole foil
  const scene = craftSceneOf(session.scene);
  const shown = shownOf(scene, layers, {}, ["flaps.flap_port"]);
  expect(
    outlinedOf(scene, shown, ["flaps.flap_port"], view.parts.keys()).size,
  ).toBe(0);
  expect(marks.flaps.get("flap_port")!.visible).toBe(true);
  expect(marks.flaps.get("flap_stbd")!.visible).toBe(false);
  expect(marks.hinges.get("front_foil")!.visible).toBe(false); // the layer is off
  // the actuator of the flap: the flap is marked as when it is selected
  apply(viewedThings(session.craft, ["actuators.flap_port"]));
  expect(marks.flaps.get("flap_port")!.visible).toBe(true);
  expect(colourOf("front_foil")).toBe(foil);
  // the actuator of a joint: the joint and the parts that it carries
  apply(viewedThings(session.craft, ["actuators.rake_port"]));
  expect(marks.frames.get("rake_port")!.visible).toBe(true);
  expect(marks.flaps.get("flap_port")!.visible).toBe(false);
  expect(colourOf("front_foil")).toBe(
    new Color(foil).multiplyScalar(DIM).getHex(),
  );
  apply([]);
  expect(marks.flaps.get("flap_port")!.visible).toBe(false);
  expect(colourOf("front_foil")).toBe(foil);
});

test("shownOf is the rule of the visible flags: a loft and a group are shown when their objects are", () => {
  const { session, view, layers, apply } = minipoc();
  layers.isolate(["rudder_port"]);
  layers.set("loft", false, "front_foil");
  apply();
  const check = () => {
    const shown = shownOf(craftSceneOf(session.scene), layers);
    for (const [name, objects] of view.parts)
      expect(shown.loft(name)).toBe(objects.loft.visible);
    for (const [name, meshes] of view.references)
      for (const [group, mesh] of meshes)
        expect(shown.group(name, group)).toBe(mesh.visible);
  };
  check();
  layers.showAll();
  apply();
  check();
  layers.setReference("planform", false);
  apply();
  check();
});

test("the lattice is a dark ink on a shown loft and the colour of the part with no loft; it has its depth bias", () => {
  const { view, layers, apply } = minipoc();
  layers.set("lattice", true);
  apply();
  const objects = view.parts.get("front_foil")!;
  const lattice = objects.lattice!;
  const own = new Color(lattice.material.userData.colour as number);
  expect(lattice.material.color.getHex()).toBe(
    own.clone().multiplyScalar(LATTICE_INK).getHex(),
  );
  expect(lattice.material.polygonOffset).toBe(true);
  expect(lattice.material.polygonOffsetUnits).toBe(LATTICE_BIAS.units);
  expect(objects.loft.material.polygonOffset).toBe(false);
  layers.set("loft", false);
  expect(apply()).toBe(true);
  expect(lattice.material.color.getHex()).toBe(own.getHex());
});

test("a selected part whose loft is off for all parts, with no value of its own, is drawn; the others follow the layers", () => {
  const { view, layers, apply } = minipoc();
  layers.set("loft", false);
  apply(["rudder_port"]);
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(name === "rudder_port");
  // with nothing selected the layers decide
  apply();
  for (const objects of view.parts.values())
    expect(objects.loft.visible).toBe(false);
});

test("a selected part whose OWN loft value is off is not drawn: its own layers apply (design 8)", () => {
  const { session, view, layers, apply } = minipoc();
  layers.set("loft", false, "rudder_port");
  apply(["rudder_port"]);
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(name !== "rudder_port");
  expect(
    shownOf(craftSceneOf(session.scene), layers, {}, ["rudder_port"]).loft(
      "rudder_port",
    ),
  ).toBe(false);
  // its own value on, with the loft of all parts off: drawn
  layers.set("loft", false);
  layers.set("loft", true, "rudder_port");
  apply(["rudder_port"]);
  expect(view.parts.get("rudder_port")!.loft.visible).toBe(true);
});

test("after an isolation of other things, the own layers of a selected part apply: lattice, outlines and hinge lines", () => {
  const { session, view, marks, layers, apply } = minipoc();
  layers.isolate(["rudder_port"]);
  layers.set("lattice", true, "front_foil");
  layers.set("hinges", true, "front_foil");
  apply(["front_foil"]);
  const foil = view.parts.get("front_foil")!;
  expect(foil.loft.visible).toBe(true);
  expect(foil.lattice!.visible).toBe(true);
  expect(foil.outlines.visible).toBe(true);
  expect(marks.hinges.get("front_foil")!.visible).toBe(true);
  const shown = shownOf(craftSceneOf(session.scene), layers, {}, [
    "front_foil",
  ]);
  expect(shown.outlines("front_foil")).toBe(true);
  expect(shown.hinges("front_foil")).toBe(true);
  layers.set("outlines", false, "front_foil");
  layers.set("hinges", false, "front_foil");
  apply(["front_foil"]);
  expect(foil.outlines.visible).toBe(false);
  expect(marks.hinges.get("front_foil")!.visible).toBe(false);
  // not selected: the isolation hides it
  apply();
  expect(foil.loft.visible).toBe(false);
  expect(foil.lattice!.visible).toBe(false);
});

test("an isolation of other things does not hide a selected part or a selected reference", () => {
  const { view, layers, apply } = minipoc();
  layers.isolate(["front_foil"]);
  apply(["rudder_port"]);
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(
      name === "front_foil" || name === "rudder_port",
    );
  const mesh = view.references.get("planform")!.get("front_foil_planform")!;
  apply(["references.planform"]);
  expect(mesh.visible).toBe(true);
  apply();
  expect(mesh.visible).toBe(false);
});

test("a selected reference is drawn when its layer is off; a CAD group that is off stays hidden, the other groups show", () => {
  const groups = [
    { name: "upper", first: 0, count: 2 },
    { name: "lower", first: 2, count: 2 },
  ];
  const { session, view, layers, apply } = minipoc(groups);
  const meshes = view.references.get("planform")!;
  layers.setReference("planform", false);
  apply(["references.planform"]);
  for (const mesh of meshes.values()) expect(mesh.visible).toBe(true);
  apply();
  for (const mesh of meshes.values()) expect(mesh.visible).toBe(false);
  layers.setReference("planform", true);
  layers.setGroup("planform", "upper", false);
  apply(["references.planform"]);
  expect(meshes.get("upper")!.visible).toBe(false);
  expect(meshes.get("lower")!.visible).toBe(true);
  const shown = shownOf(craftSceneOf(session.scene), layers, {}, [
    "references.planform",
  ]);
  expect(shown.group("planform", "upper")).toBe(false);
  expect(shown.group("planform", "lower")).toBe(true);
  // the layer of the reference off too: the selection draws the groups that are on
  layers.setReference("planform", false);
  apply(["references.planform"]);
  expect(meshes.get("upper")!.visible).toBe(false);
  expect(meshes.get("lower")!.visible).toBe(true);
});

test("with the mesh shown the lattice of each part shows also when its layer is off; a part with no lattice has nothing to show", () => {
  const { session, view, layers, apply } = minipoc();
  const segments = (name: string) =>
    (view.parts.get(name)!.lattice?.geometry.instanceCount ?? 0) > 0;
  expect([...view.parts.keys()].filter(segments).length).toBe(7);
  expect(view.parts.get("pod_port")!.lattice).toBe(null);
  expect(layers.visibleOf("lattice")).toBe(false);
  expect(apply([], { mesh: true })).toBe(true);
  for (const [name, objects] of view.parts)
    expect(objects.lattice?.visible ?? false).toBe(segments(name));
  const shown = shownOf(craftSceneOf(session.scene), layers, { mesh: true });
  for (const name of view.parts.keys()) expect(shown.lattice(name)).toBe(true);
  expect(
    shownOf(craftSceneOf(session.scene), layers).lattice("front_foil"),
  ).toBe(false);
  apply();
  for (const objects of view.parts.values())
    expect(objects.lattice?.visible ?? false).toBe(false);
});

test("the one rule of what is shown holds a selected part whose loft layer is off and a selected reference whose layer is off", () => {
  const { session, view, layers, apply } = minipoc();
  layers.set("loft", false);
  layers.setReference("planform", false);
  const selected = ["rudder_port", "references.planform"];
  const shown = shownOf(craftSceneOf(session.scene), layers, {}, selected);
  expect(shown.loft("rudder_port")).toBe(true);
  expect(shown.loft("front_foil")).toBe(false);
  expect(shown.group("planform", "front_foil_planform")).toBe(true);
  const none = shownOf(craftSceneOf(session.scene), layers);
  expect(none.loft("rudder_port")).toBe(false);
  expect(none.group("planform", "front_foil_planform")).toBe(false);
  // the visible flags follow the same rule
  apply(selected);
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(shown.loft(name));
  for (const [name, meshes] of view.references)
    for (const [group, mesh] of meshes)
      expect(mesh.visible).toBe(shown.group(name, group));
});

test("a selected part whose loft layer is off has its outline; a part that is not drawn has none", () => {
  const { session, view, layers } = minipoc();
  layers.set("loft", false);
  const outlined = (selected: string[]) =>
    outlinedOf(
      craftSceneOf(session.scene),
      shownOf(craftSceneOf(session.scene), layers, {}, selected),
      selected,
      view.parts.keys(),
    );
  expect(outlined(["rudder_port"])).toEqual(new Set(["rudder_port"]));
  // a selected frame marks its parts, but the selection does not draw them
  expect(outlined(["frames.yaw_port"])).toEqual(new Set());
  layers.set("loft", true);
  expect(outlined(["frames.yaw_port"])).toEqual(
    new Set(["rudder_port", "elevator_port"]),
  );
  expect(outlined([])).toEqual(new Set());
});

test("the mass layer is off at the start; a selected point mass shows its mark; the group Mass shows each mass mark and makes the lofts faint", () => {
  const { session, view, mass, layers, apply } = drawn("small");
  const visible = () =>
    [...mass.objects]
      .filter(([, g]) => g.visible)
      .map(([key]) => key)
      .sort();
  /** The ink of the outlines of each part with no faint loft. */
  const inks = new Map(
    [...view.parts].map(([name, part]) => [
      name,
      part.outlines.material.color.clone(),
    ]),
  );
  const faint = (name: string) => {
    const material = view.parts.get(name)!.loft.material;
    // the outlines of the stations are faint with the loft (a lighter ink), and not without
    const lines = view.parts.get(name)!.outlines.material;
    const ink = inks.get(name)!;
    const light = ink.clone().lerp(new Color("#ffffff"), 1 - FAINT_OUTLINE);
    expect(light.equals(ink)).toBe(false);
    expect(lines.color.equals(material.transparent ? light : ink)).toBe(true);
    expect(lines.transparent).toBe(false); // an opaque line: only its colour changes
    return material.transparent && material.opacity === FAINT_OPACITY;
  };
  expect(layers.visibleOf("mass")).toBe(false);
  apply();
  expect(visible()).toEqual([]);
  expect(faint("wing")).toBe(false);
  // a selected point mass: its ball only, the lofts faint
  apply(["ballast"]);
  expect(visible()).toEqual(["ballast"]);
  expect(faint("wing")).toBe(true);
  expect(faint("stay")).toBe(true);
  expect(
    shownOf(craftSceneOf(session.scene), layers, {}, ["ballast"]).faint,
  ).toBe(true);
  // the group Mass: the body and each point mass, not the radar and the propeller
  apply([], { mass: true });
  expect(visible()).toEqual([BODY, "ballast"].sort());
  expect(faint("wing")).toBe(true);
  expect(
    shownOf(craftSceneOf(session.scene), layers, { mass: true }).faint,
  ).toBe(true);
  // the layer on: each mark; the lofts are not faint
  layers.set("mass", true);
  apply();
  expect(visible()).toEqual([BODY, "ballast", "prop", "radar"].sort());
  expect(faint("wing")).toBe(false);
  expect(view.parts.get("wing")!.loft.material.opacity).toBe(1);
  expect(apply()).toBe(false); // no change: no frame
});

test("a selected radar or propeller shows its mark and makes the lofts faint; a selected part does not", () => {
  const { session, view, mass, layers, apply } = drawn("small");
  apply(["radar"]);
  expect(mass.objects.get("radar")!.visible).toBe(true);
  expect(mass.objects.get(BODY)!.visible).toBe(false);
  expect(view.parts.get("wing")!.loft.material.transparent).toBe(true);
  apply(["stay"]);
  expect(shownOf(craftSceneOf(session.scene), layers, {}, ["stay"]).faint).toBe(
    false,
  );
  expect(view.parts.get("wing")!.loft.material.transparent).toBe(false);
  for (const group of mass.objects.values()) expect(group.visible).toBe(false);
  // a frame, an actuator, a reference: not faint
  for (const thing of ["frames.rake", "actuators.rake", "references.hull"])
    expect(
      shownOf(craftSceneOf(session.scene), layers, {}, [thing]).faint,
    ).toBe(false);
  // a point mass with a part: the part has a loft
  expect(
    shownOf(craftSceneOf(session.scene), layers, {}, ["ballast", "stay"]).faint,
  ).toBe(false);
  // the propellers of the MiniPOC: a selected propeller shows its own disc only
  const scene = craftSceneOf(recordedOf("minipoc", "scene"))!;
  const shown = shownOf(scene, new Layers(), {}, ["prop_port"]);
  expect(shown.mass("prop_port")).toBe(true);
  expect(shown.mass("prop_stbd")).toBe(false);
  expect(shown.faint).toBe(true);
  // the layer on: each mark of the MiniPOC
  const layersOn = new Layers();
  layersOn.set("mass", true);
  const all = shownOf(scene, layersOn);
  for (const key of [
    BODY,
    "prop_port",
    "prop_stbd",
    "radar_port",
    "radar_stbd",
  ])
    expect(all.mass(key)).toBe(true);
});

test("a selected mass item, radar or propeller has the look of a chosen mark; the group Mass and the layer choose none", () => {
  const { session, mass, layers, apply } = drawn("small");
  const ballOf = (name: string) =>
    mass.objects.get(name)!.getObjectByName("ball") as unknown as {
      material: { color: Color };
    };
  const accent = new Color(MARK_COLOURS.selection);
  const chosen = (name: string) => ballOf(name).material.color.equals(accent);
  apply(["ballast"]);
  expect(chosen("ballast")).toBe(true);
  expect(apply(["ballast"])).toBe(false); // no change: no frame
  // the group Mass: each mass mark shows, none is chosen
  expect(apply([], { mass: true })).toBe(true);
  expect(chosen("ballast")).toBe(false);
  const group = shownOf(craftSceneOf(session.scene), layers, { mass: true });
  for (const key of [BODY, "ballast", "radar"])
    expect(group.chosen(key)).toBe(false);
  // the layer on: no mark is chosen; the body selected: only the body
  layers.set("mass", true);
  const body = shownOf(craftSceneOf(session.scene), layers, {}, [BODY]);
  expect(body.chosen(BODY)).toBe(true);
  expect(body.chosen("ballast")).toBe(false);
  expect(shownOf(craftSceneOf(session.scene), layers).chosen(BODY)).toBe(false);
  // a propeller: its own disc
  const prop = shownOf(craftSceneOf(session.scene), new Layers(), {}, ["prop"]);
  expect(prop.chosen("prop")).toBe(true);
});

test("the layer grid: shownOf gives its state, whatever the selection and the isolation; applyShown sets the group of the grid and the axes", () => {
  const { session, layers, grid, apply } = minipoc();
  const scene = craftSceneOf(session.scene);
  expect(shownOf(scene, layers).grid).toBe(true); // on at the start
  apply();
  expect(grid.group.visible).toBe(true);
  layers.set("grid", false);
  expect(shownOf(scene, layers).grid).toBe(false);
  expect(apply()).toBe(true); // one frame
  expect(grid.group.visible).toBe(false);
  expect(apply()).toBe(false);
  for (const on of [false, true]) {
    layers.set("grid", on);
    layers.isolate(["rudder_port"]);
    expect(
      shownOf(scene, layers, { mass: true, mesh: true }, ["front_foil"]).grid,
    ).toBe(on);
    expect(shownOf(scene, layers, {}, [BODY]).grid).toBe(on);
    layers.showAll();
    expect(shownOf(scene, layers, {}, ["planform"]).grid).toBe(on);
  }
});

test("an eye that is off hides the parts and the reference of its file, also when they are selected: the lofts, the lattices, the outlines, the hinge lines and the flap marks; the switches stay", () => {
  const { session, view, marks, layers, apply } = drawn("minipoc", [
    ...madeLatticesOf("minipoc"),
    madeReference("MINIPOC_2m_cut", [{ name: "hull", first: 0, count: 4 }]),
  ]);
  layers.takeShows(session.tree);
  layers.set("lattice", true);
  layers.set("hinges", true);
  const front = "files/assets/front_251017_v4.foil";
  const hull = "files/assets/MINIPOC_2m_cut.stl";
  layers.eye(front, false);
  layers.eye(hull, false);
  const selected = [
    "front_foil",
    "flaps.flap_port",
    "references.MINIPOC_2m_cut",
  ];
  apply(selected);
  for (const name of ["front_foil", "front_strut_port", "front_strut_stbd"]) {
    const objects = view.parts.get(name)!;
    expect(objects.loft.visible, name).toBe(false);
    expect(objects.lattice!.visible, name).toBe(false);
    expect(objects.outlines.visible, name).toBe(false);
  }
  expect(marks.hinges.get("front_foil")!.visible).toBe(false);
  expect(marks.flaps.get("flap_port")!.visible).toBe(false);
  expect(view.references.get("MINIPOC_2m_cut")!.get("hull")!.visible).toBe(
    false,
  );
  // the other parts follow their layers
  expect(view.parts.get("rudder_port")!.loft.visible).toBe(true);
  expect(view.parts.get("rudder_port")!.lattice!.visible).toBe(true);
  const shown = shownOf(craftSceneOf(session.scene), layers, {}, selected);
  expect(shown.allowed("front_strut_port")).toBe(false);
  expect(shown.allowed("rudder_port")).toBe(true);
  expect(shown.allowed("references.MINIPOC_2m_cut")).toBe(false);
  // the eye on again: the selection shows
  layers.eye(front, true);
  layers.eye(hull, true);
  apply(selected);
  expect(view.parts.get("front_foil")!.loft.visible).toBe(true);
  expect(marks.flaps.get("flap_port")!.visible).toBe(true);
  expect(view.references.get("MINIPOC_2m_cut")!.get("hull")!.visible).toBe(
    true,
  );
});

test("the layer water: on at the start; shownOf gives its state, whatever the selection", () => {
  const { session, layers } = minipoc();
  const scene = craftSceneOf(session.scene);
  expect(shownOf(scene, layers).water).toBe(true);
  expect(shownOf(scene, layers, {}, ["front_foil"]).water).toBe(true);
  layers.set("water", false);
  expect(shownOf(scene, layers).water).toBe(false);
});
