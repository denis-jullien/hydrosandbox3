import { expect, test } from "vitest";
import { Color, Vector3 } from "three/webgpu";
import { drawn, tabOf } from "#lib/testing/drawn.ts";
import {
  DIM,
  LATTICE_INK,
  SELECTED_REFERENCE,
  outlinedOf,
  shownOf,
} from "./show.ts";
import { BODY } from "#lib/link/protocol.ts";
import { Layers } from "#lib/state/layers.svelte.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { MARK_COLOURS } from "./mass_marks.ts";
import { FAINT_OPACITY, FAINT_OUTLINE, LATTICE_BIAS } from "./parts.ts";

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

test("isolate shows only the isolated parts; a frame isolates the parts on it and on its child frames; the marks follow", () => {
  const { view, marks, layers, apply } = drawn();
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
  // the outline is the main mark (outline.ts): no tint
  expect(view.parts.get("rudder_port")!.loft.material.emissive.getHex()).toBe(
    0,
  );
  apply([]);
  expect(colourOf("front_foil")).toBe(base.foil);
});

test("a selected frame marks the parts that it carries and shows its own mark", () => {
  const { view, marks, apply } = drawn();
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
  const { view, apply } = drawn();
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

test("a servo with no frame (a flap) dims nothing; a servo of a frame marks that frame", () => {
  const { view, marks, apply } = drawn();
  const foil = view.parts.get("front_foil")!.loft.material.color.getHex();
  apply(["front_flap_port"]);
  expect(view.parts.get("front_foil")!.loft.material.color.getHex()).toBe(foil);
  apply(["rake_port"]);
  expect(marks.frames.get("rake_port")!.visible).toBe(true);
  expect(view.parts.get("front_foil")!.loft.material.color.getHex()).not.toBe(
    foil,
  );
});

test("shownOf is the rule of the visible flags: a loft and a group are shown when their objects are", () => {
  const { session, view, layers, apply } = drawn();
  layers.isolate(["rudder_port"]);
  layers.set("loft", false, "front_foil");
  apply();
  const check = () => {
    const shown = shownOf(tabOf(session.scene), layers);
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
  const { view, layers, apply } = drawn();
  layers.set("lattice", true);
  apply();
  const objects = view.parts.get("front_foil")!;
  const own = new Color(objects.lattice.material.userData.colour as number);
  expect(objects.lattice.material.color.getHex()).toBe(
    own.clone().multiplyScalar(LATTICE_INK).getHex(),
  );
  expect(objects.lattice.material.polygonOffset).toBe(true);
  expect(objects.lattice.material.polygonOffsetUnits).toBe(LATTICE_BIAS.units);
  expect(objects.loft.material.polygonOffset).toBe(false);
  layers.set("loft", false);
  expect(apply()).toBe(true);
  expect(objects.lattice.material.color.getHex()).toBe(own.getHex());
});

test("a selected part whose loft is off for all parts, with no value of its own, is drawn; the others follow the layers", () => {
  const { view, layers, apply } = drawn();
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
  const { session, view, layers, apply } = drawn();
  layers.set("loft", false, "rudder_port");
  apply(["rudder_port"]);
  for (const [name, objects] of view.parts)
    expect(objects.loft.visible).toBe(name !== "rudder_port");
  expect(
    shownOf(tabOf(session.scene), layers, {}, ["rudder_port"]).loft(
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
  const { session, view, marks, layers, apply } = drawn();
  layers.isolate(["rudder_port"]);
  layers.set("lattice", true, "front_foil");
  layers.set("hinges", true, "front_foil");
  apply(["front_foil"]);
  const foil = view.parts.get("front_foil")!;
  expect(foil.loft.visible).toBe(true);
  expect(foil.lattice.visible).toBe(true);
  expect(foil.outlines.visible).toBe(true);
  expect(marks.hinges.get("front_foil")!.visible).toBe(true);
  const shown = shownOf(tabOf(session.scene), layers, {}, ["front_foil"]);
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
  expect(foil.lattice.visible).toBe(false);
});

test("an isolation of other things does not hide a selected part or a selected reference", () => {
  const { view, layers, apply } = drawn();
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
  const { session, view, layers, apply } = drawn(groups);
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
  const shown = shownOf(tabOf(session.scene), layers, {}, [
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

test("with the mesh shown the lattice of each part shows also when its layer is off; a part with no lattice stays hidden", () => {
  const { session, view, layers, apply } = drawn();
  const segments = (name: string) =>
    view.parts.get(name)!.lattice.geometry.instanceCount > 0;
  expect([...view.parts.keys()].filter(segments).length).toBeGreaterThan(0);
  expect(layers.visibleOf("lattice")).toBe(false);
  expect(apply([], { mesh: true })).toBe(true);
  for (const [name, objects] of view.parts)
    expect(objects.lattice.visible).toBe(segments(name));
  const shown = shownOf(tabOf(session.scene), layers, { mesh: true });
  for (const name of view.parts.keys()) expect(shown.lattice(name)).toBe(true);
  expect(shownOf(tabOf(session.scene), layers).lattice("front_foil")).toBe(
    false,
  );
  apply();
  for (const objects of view.parts.values())
    expect(objects.lattice.visible).toBe(false);
});

test("the one rule of what is shown holds a selected part whose loft layer is off and a selected reference whose layer is off", () => {
  const { session, view, layers, apply } = drawn();
  layers.set("loft", false);
  layers.setReference("planform", false);
  const selected = ["rudder_port", "references.planform"];
  const shown = shownOf(tabOf(session.scene), layers, {}, selected);
  expect(shown.loft("rudder_port")).toBe(true);
  expect(shown.loft("front_foil")).toBe(false);
  expect(shown.group("planform", "front_foil_planform")).toBe(true);
  const none = shownOf(tabOf(session.scene), layers);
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
  const { session, view, layers } = drawn();
  layers.set("loft", false);
  const outlined = (selected: string[]) =>
    outlinedOf(
      tabOf(session.scene),
      shownOf(tabOf(session.scene), layers, {}, selected),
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
  const { session, view, mass, layers, apply } = drawn(undefined, "cat_mass");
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
  expect(faint("front_foil")).toBe(false);
  // a selected point mass: its ball only, the lofts faint
  apply(["rudder_mass_port"]);
  expect(visible()).toEqual(["rudder_mass_port"]);
  expect(faint("front_foil")).toBe(true);
  expect(faint("rudder_port")).toBe(true);
  expect(
    shownOf(tabOf(session.scene), layers, {}, ["rudder_mass_port"]).faint,
  ).toBe(true);
  // the group Mass: the body and each point mass, not the radar
  apply([], { mass: true });
  expect(visible()).toEqual(
    [BODY, "rudder_mass_port", "rudder_mass_stbd"].sort(),
  );
  expect(faint("front_foil")).toBe(true);
  expect(shownOf(tabOf(session.scene), layers, { mass: true }).faint).toBe(
    true,
  );
  // the layer on: each mark; the lofts are not faint
  layers.set("mass", true);
  apply();
  expect(visible()).toEqual(
    [BODY, "radar", "rudder_mass_port", "rudder_mass_stbd"].sort(),
  );
  expect(faint("front_foil")).toBe(false);
  expect(view.parts.get("front_foil")!.loft.material.opacity).toBe(1);
  expect(apply()).toBe(false); // no change: no frame
});

test("a selected radar or propeller shows its mark and makes the lofts faint; a selected part does not", () => {
  const { session, view, mass, layers, apply } = drawn(undefined, "cat_mass");
  apply(["radar"]);
  expect(mass.objects.get("radar")!.visible).toBe(true);
  expect(mass.objects.get(BODY)!.visible).toBe(false);
  expect(view.parts.get("front_foil")!.loft.material.transparent).toBe(true);
  apply(["rudder_port"]);
  expect(shownOf(tabOf(session.scene), layers, {}, ["rudder_port"]).faint).toBe(
    false,
  );
  expect(view.parts.get("front_foil")!.loft.material.transparent).toBe(false);
  for (const group of mass.objects.values()) expect(group.visible).toBe(false);
  // a frame, a servo, a reference: not faint in this slice
  for (const thing of ["frames.rake_port", "rake_port", "references.planform"])
    expect(shownOf(tabOf(session.scene), layers, {}, [thing]).faint).toBe(
      false,
    );
  // a point mass with a part: the part has a loft
  expect(
    shownOf(tabOf(session.scene), layers, {}, [
      "rudder_mass_port",
      "rudder_port",
    ]).faint,
  ).toBe(false);
  // the propellers of the MiniPOC
  const minipoc = tabOf(minipocScene().scene)!;
  const shown = shownOf(minipoc, new Layers(), {}, ["prop_port"]);
  expect(shown.mass("prop_port")).toBe(true);
  expect(shown.mass("prop_stbd")).toBe(false);
  expect(shown.faint).toBe(true);
});

test("a selected shaft shows the disc of each propeller that it drives, and no other", () => {
  const minipoc = tabOf(minipocScene().scene)!;
  const layers = new Layers();
  const shown = shownOf(minipoc, layers, {}, ["shaft_stbd"]);
  expect(shown.mass("prop_stbd")).toBe(true);
  expect(shown.mass("prop_port")).toBe(false);
  expect(shown.mass("radar_stbd")).toBe(false);
  expect(shown.mass(BODY)).toBe(false);
  expect(shown.faint).toBe(true);
  // a servo is not a shaft: it shows no disc
  const servo = shownOf(minipoc, layers, {}, ["rake_port"]);
  expect(servo.mass("prop_port") || servo.mass("prop_stbd")).toBe(false);
  // the layer on: each mark of the MiniPOC
  layers.set("mass", true);
  const all = shownOf(minipoc, layers);
  for (const key of [
    BODY,
    "prop_port",
    "prop_stbd",
    "radar_port",
    "radar_stbd",
  ])
    expect(all.mass(key)).toBe(true);
  expect(all.mass("shaft_port")).toBe(false); // a shaft has no mark of its own
});

test("a selected mass item, radar or propeller has the look of a chosen mark; a selected shaft chooses the propellers that it drives; the group Mass and the layer choose none", () => {
  const { session, mass, layers, apply } = drawn(undefined, "cat_mass");
  const ballOf = (name: string) =>
    mass.objects.get(name)!.getObjectByName("ball") as unknown as {
      material: { color: Color };
    };
  const accent = new Color(MARK_COLOURS.selection);
  const chosen = (name: string) => ballOf(name).material.color.equals(accent);
  apply(["rudder_mass_port"]);
  expect(chosen("rudder_mass_port")).toBe(true);
  expect(chosen("rudder_mass_stbd")).toBe(false);
  expect(apply(["rudder_mass_port"])).toBe(false); // no change: no frame
  // the group Mass: each mass mark shows, none is chosen
  expect(apply([], { mass: true })).toBe(true);
  expect(chosen("rudder_mass_port")).toBe(false);
  const group = shownOf(tabOf(session.scene), layers, { mass: true });
  for (const key of [BODY, "rudder_mass_port", "radar"])
    expect(group.chosen(key)).toBe(false);
  // the layer on: no mark is chosen; the body selected: only the body
  layers.set("mass", true);
  const body = shownOf(tabOf(session.scene), layers, {}, [BODY]);
  expect(body.chosen(BODY)).toBe(true);
  expect(body.chosen("rudder_mass_port")).toBe(false);
  expect(shownOf(tabOf(session.scene), layers).chosen(BODY)).toBe(false);
  // a shaft of the MiniPOC
  const minipoc = tabOf(minipocScene().scene)!;
  const shaft = shownOf(minipoc, new Layers(), {}, ["shaft_stbd"]);
  expect(shaft.chosen("prop_stbd")).toBe(true);
  expect(shaft.chosen("prop_port")).toBe(false);
  expect(shaft.chosen("shaft_stbd")).toBe(false); // a shaft has no mark
});

test("the layer grid: shownOf gives its state, whatever the selection and the isolation; applyShown sets the group of the grid and the axes", () => {
  const { session, layers, grid, apply } = drawn();
  const scene = tabOf(session.scene);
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

test("the tab aft of cat_mass: the view draws the parts rudder and elevator of the copy as written and no other, with the arrays of the craft (no copy); the shown rule names them by the ids of the piece; the ball of the point mass and no mark of the totals", () => {
  const d = drawn(undefined, "cat_mass", "aft");
  expect([...d.view.parts.keys()].sort()).toEqual([
    "piece.aft.elevator",
    "piece.aft.rudder",
  ]);
  const shown = shownOf(d.scene, d.layers);
  for (const name of d.view.parts.keys()) expect(shown.loft(name)).toBe(true);
  for (const [name, final] of [
    ["piece.aft.rudder", "rudder_stbd"],
    ["piece.aft.elevator", "elevator_stbd"],
  ]) {
    const arrays = d.session.parts.get(final)!.arrays;
    const geometry = d.view.parts.get(name)!.loft.geometry;
    expect(geometry.getAttribute("position").array).toBe(arrays.loft_points);
    expect(geometry.getIndex()!.array).toBe(arrays.loft_triangles);
  }
  expect([...d.mass.objects.keys()]).toEqual(["piece.aft.rudder_mass"]);
  expect(shown.mass(BODY)).toBe(false);
  // the ball has the size that it has in the craft tab
  const craft = drawn(undefined, "cat_mass");
  expect(d.mass.anchorOf("piece.aft.rudder_mass")!.clear).toEqual(
    craft.mass.anchorOf("rudder_mass_stbd")!.clear,
  );
  // a selected frame of the piece marks the parts on it (the outline and the dim)
  d.apply(["piece.aft.frames.rake"]);
  expect(d.marks.frames.get("rake")!.visible).toBe(true);
  expect(
    outlinedOf(d.scene, shown, ["piece.aft.frames.rake"], d.view.parts.keys()),
  ).toEqual(new Set(["piece.aft.rudder", "piece.aft.elevator"]));
});

test("the tab aft: the arrays and the hinge lines are moved by minus the offset, the marks of the piece are not; the ball of rudder_mass and the pivot of rake are at the same place relative to the rudder as in the craft tab", () => {
  const piece = drawn(undefined, "cat_mass", "aft");
  const craft = drawn(undefined, "cat_mass");
  expect(piece.marks.hingeGroup.parent).toBe(piece.moved);
  expect(piece.view.group.parent).toBe(piece.moved);
  expect(piece.mass.group.parent).toBe(null);
  const offset = piece.session.scene!.pieces.aft.offset_m;
  expect(piece.moved.position.toArray()).toEqual(offset.map((v) => -v));
  expect(craft.moved.position.toArray()).toEqual([0, 0, 0]);
  /** The centre of the box of the loft of `part` in the axes of the tab. */
  const centre = (d: ReturnType<typeof drawn>, part: string) => {
    d.moved.updateMatrixWorld(true);
    const loft = d.view.parts.get(part)!.loft;
    loft.geometry.computeBoundingBox();
    return loft.geometry
      .boundingBox!.clone()
      .applyMatrix4(loft.matrixWorld)
      .getCenter(new Vector3());
  };
  const ball = (d: ReturnType<typeof drawn>, key: string) =>
    d.mass.anchorOf(key)!.point;
  const inPiece = ball(piece, "piece.aft.rudder_mass").sub(
    centre(piece, "piece.aft.rudder"),
  );
  const inCraft = ball(craft, "rudder_mass_stbd").sub(
    centre(craft, "rudder_stbd"),
  );
  for (const k of [0, 1, 2])
    expect(inPiece.getComponent(k)).toBeCloseTo(inCraft.getComponent(k), 6);
  const pivot = (d: ReturnType<typeof drawn>, frame: string, part: string) =>
    d.marks.pivot(frame)!.position.clone().sub(centre(d, part));
  const a = pivot(piece, "rake", "piece.aft.rudder");
  const b = pivot(craft, "rake_stbd", "rudder_stbd");
  for (const k of [0, 1, 2])
    expect(a.getComponent(k)).toBeCloseTo(b.getComponent(k), 6);
});
