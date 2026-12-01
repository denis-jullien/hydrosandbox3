import { expect, test } from "vitest";
import { Box3, Group, Vector3 } from "three/webgpu";
import { BODY } from "#lib/link/protocol.ts";
import { drawn, tabOf } from "#lib/testing/drawn.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { boxOfThings, pointsOfThings, shownBox, shownPoints } from "./boxes.ts";
import {
  fit,
  preset,
  project,
  START_VIEW,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { ballRadius } from "./mark_shapes.ts";
import { craftSize, MassMarks } from "./mass_marks.ts";
import { craftScene } from "./tab_scene.ts";

/** A drawn view under a root turned as the stage turns it (body axes shown with z up). */
function rooted(...args: Parameters<typeof drawn>) {
  const d = drawn(...args);
  const root = new Group();
  root.rotation.x = Math.PI;
  root.add(d.moved, d.marks.group, d.mass.group);
  root.updateMatrixWorld();
  return { ...d, root };
}

/** The box in view axes of the triangles `first` to `first + count - 1` of the reference. */
function trianglesBox(
  d: ReturnType<typeof rooted>,
  first: number,
  count: number,
): Box3 {
  const { points, triangles } = d.session.references.get("planform")!.arrays!;
  const box = new Box3();
  for (let k = first * 3; k < (first + count) * 3; k += 1) {
    const i = triangles[k] * 3;
    box.expandByPoint(new Vector3(points[i], -points[i + 1], -points[i + 2]));
  }
  return box;
}

const close = (a: Box3, b: Box3) => {
  for (const key of ["min", "max"] as const)
    for (const axis of ["x", "y", "z"] as const)
      expect(a[key][axis]).toBeCloseTo(b[key][axis], 5);
};

test("Isolate, then Fit: the box of what is shown is the box of the isolated part", () => {
  const d = rooted();
  d.layers.isolate(["rudder_port"]);
  d.apply();
  const box = shownBox(d.view);
  const loft = new Box3().setFromObject(d.view.parts.get("rudder_port")!.loft);
  close(box, loft);
});

test("the lattice, the outlines and the marks of the frames never widen the box; a part with its loft off still counts", () => {
  const d = rooted();
  d.apply();
  const before = shownBox(d.view);
  d.layers.set("lattice", true);
  d.layers.set("frames", true);
  d.layers.set("hinges", true);
  d.layers.set("loft", false);
  d.apply();
  close(shownBox(d.view), before);
});

test("a group that the message hides is not in the box; a reference with one shown group gives the box of that group", () => {
  const d = rooted([
    { name: "shown", first: 0, count: 2, visible: true },
    { name: "hidden", first: 2, count: 2, visible: false },
  ]);
  d.layers.isolate(["references.planform"]); // no part: the box is that of the reference
  d.apply();
  const group = trianglesBox(d, 0, 2);
  expect(group.equals(trianglesBox(d, 0, 4))).toBe(false); // the test can see a difference
  close(shownBox(d.view), group);
  // the Fit of the thing panel for the reference: its shown groups too
  close(
    boxOfThings(
      ["references.planform"],
      d.view,
      tabOf(d.session.scene),
      d.root,
    ),
    group,
  );
});

test("the box of a part is its loft; of a frame its pivot; a servo has none", () => {
  const d = rooted();
  d.apply();
  const box = boxOfThings(
    ["rudder_port"],
    d.view,
    tabOf(d.session.scene),
    d.root,
  );
  close(box, new Box3().setFromObject(d.view.parts.get("rudder_port")!.loft));
  expect(box.min.y).toBeGreaterThan(0); // port: -y body, +y view
  const rake = d.session.scene!.frames.find((f) => f.name === "rake_port")!;
  const pivot = boxOfThings(
    ["frames.rake_port"],
    d.view,
    tabOf(d.session.scene),
    d.root,
  );
  expect(pivot.min.x).toBeCloseTo(rake.pivot[0], 6);
  expect(pivot.min.y).toBeCloseTo(-rake.pivot[1], 6);
  expect(pivot.min.z).toBeCloseTo(-rake.pivot[2], 6);
  expect(pivot.max.equals(pivot.min)).toBe(true);
  expect(
    boxOfThings(
      ["rake_port"],
      d.view,
      tabOf(d.session.scene),
      d.root,
    ).isEmpty(),
  ).toBe(true);
});

/** The box of the points `points`. */
const boxOf = (points: Vec3[]): Box3 =>
  new Box3().setFromPoints(points.map((p) => new Vector3(...p)));

test("the points of a point mass hold its ball; the points of the body are on the rings and at the two centres; a thing with a mark and a shaft add no box", () => {
  const d = rooted(undefined, "cat_mass");
  d.apply();
  const scene = d.scene!;
  const size = craftSize(d.session.scene, d.session.parts);
  const mass = scene.point_masses.find((m) => m.name === "rudder_mass_port")!;
  const r = ballRadius(mass.mass_kg, scene.mass!.total.mass_kg, size);
  const [x, y, z] = mass.position_m;
  const centre = new Vector3(x, -y, -z); // view axes
  close(
    boxOf(pointsOfThings([mass.name], d.mass, scene)),
    new Box3(centre.clone().subScalar(r), centre.clone().addScalar(r)),
  );
  expect(boxOfThings([mass.name, BODY], d.view, scene, d.root).isEmpty()).toBe(
    true,
  );
  // the body: the two centres of gravity, and points of each ring of radius k about its axis
  const body = pointsOfThings([BODY], d.mass, scene).map(
    (p) => new Vector3(...p),
  );
  const { cg_m, axes, gyration_m } = scene.mass!.total;
  const cg = new Vector3(cg_m[0], -cg_m[1], -cg_m[2]);
  const own = scene.mass!.body.cg_m;
  const far = (p: Vector3) => Math.min(...body.map((q) => q.distanceTo(p)));
  expect(far(cg)).toBeLessThan(1e-6);
  expect(far(new Vector3(own[0], -own[1], -own[2]))).toBeLessThan(1e-6);
  const onRing = [0, 0, 0];
  for (const p of body) {
    const rel = p.clone().sub(cg);
    if (rel.length() < 0.1) continue; // a centre of gravity
    const k = [0, 1, 2].find((j) => {
      const axis = new Vector3(axes[j][0], -axes[j][1], -axes[j][2]);
      return (
        Math.abs(rel.dot(axis)) < 1e-5 &&
        Math.abs(rel.length() - gyration_m[j]) < 1e-5
      );
    });
    expect(k, "each other point is on a ring").not.toBeUndefined();
    onRing[k!] += 1;
  }
  for (const count of onRing) expect(count).toBeGreaterThan(24);
  // the points are tighter than the corners of their box: no point is at a corner
  const cube = boxOf(body.map((p): Vec3 => [p.x, p.y, p.z]));
  expect(far(cube.max)).toBeGreaterThan(0.1);
  // a shaft: the points of the propellers that it drives (the MiniPOC)
  const minipoc = craftScene(minipocScene().scene);
  const marks = new MassMarks();
  marks.sync(minipoc, 2);
  d.root.add(marks.group);
  d.root.updateMatrixWorld();
  const prop = minipoc.propellers.find((p) => p.signal === "shaft_port.speed")!;
  const shaft = pointsOfThings(["shaft_port"], marks, minipoc);
  expect(shaft).toEqual(pointsOfThings([prop.name], marks, minipoc));
  expect(shaft.length).toBeGreaterThan(24); // the rim and the ends of the axis line
  const disc = boxOf(shaft);
  const at = new Vector3(
    prop.centre_m[0],
    -prop.centre_m[1],
    -prop.centre_m[2],
  );
  expect(disc.getCenter(new Vector3()).distanceTo(at)).toBeLessThan(1e-6);
  expect(
    pointsOfThings(["rake_port", "no such thing"], marks, minipoc),
  ).toEqual([]);
  marks.dispose();
});

test("the fit of all that is shown holds each mass mark that is shown, and no hidden mark; with the layer off it is the fit of the lofts", () => {
  const d = rooted(undefined, "cat_mass");
  d.apply();
  const scene = d.session.scene!;
  const window = { w: 1600, h: 900 };
  const free = { x: 624, y: 144, w: 968, h: 628 };
  const from = preset("three_quarter", START_VIEW);
  const fitted = () =>
    fit(shownBox(d.view), from, window, free, shownPoints(d.mass));
  const inside = (p: Vec3, view: ViewState) => {
    const at = project(p, view, window);
    return (
      at.x >= free.x &&
      at.x <= free.x + free.w &&
      at.y >= free.y &&
      at.y <= free.y + free.h
    );
  };
  const radar = scene.radars[0].position_m;
  const nose: Vec3 = [radar[0], -radar[1], -radar[2]];
  // the layer is off: no point, the view of slice 1 (the first view does not change)
  expect(shownPoints(d.mass)).toEqual([]);
  const lofts = fitted();
  expect(lofts).toEqual(fit(shownBox(d.view), from, window, free));
  expect(inside(nose, lofts)).toBe(false); // the radar is ahead of the lofts
  // the layer on: the radar, its beam line, each ball and each ring are in the free area
  d.layers.set("mass", true);
  d.apply();
  const all = fitted();
  const keys = [BODY, "radar", "rudder_mass_port", "rudder_mass_stbd"];
  for (const key of keys)
    for (const p of d.mass.pointsOf(key)!) expect(inside(p, all)).toBe(true);
  expect(inside(nose, all)).toBe(true);
  // only a selected point mass shows: its ball counts, the radar does not
  d.layers.set("mass", false);
  d.apply(["rudder_mass_port"]);
  expect(shownPoints(d.mass)).toEqual(d.mass.pointsOf("rudder_mass_port"));
});

test("the tab aft: the box that Fit uses for the rudder and the elevator is the box of the two parts of the craft minus the offset", () => {
  const d = drawn(undefined, "cat_mass", "aft");
  const root = new Group();
  root.add(d.moved, d.marks.group, d.mass.group);
  root.updateMatrixWorld(true);
  const things = ["piece.aft.rudder", "piece.aft.elevator"];
  const box = boxOfThings(things, d.view, d.scene, root);
  const offset = new Vector3(...d.session.scene!.pieces.aft.offset_m);
  const expected = new Box3();
  for (const final of ["rudder_stbd", "elevator_stbd"])
    expected.union(
      new Box3().setFromArray(d.session.parts.get(final)!.arrays.loft_points),
    );
  expected.translate(offset.negate());
  close(box, expected);
});
