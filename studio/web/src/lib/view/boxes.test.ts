import { expect, test } from "vitest";
import { Box3, Group, Vector3 } from "three/webgpu";
import { BODY } from "#lib/link/protocol.ts";
import { drawn } from "#lib/testing/drawn.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { boxOfThings, shownBox } from "./boxes.ts";
import { ballRadius, craftSize, MassMarks } from "./mass_marks.ts";

/** A drawn view under a root turned as the stage turns it (body axes shown with z up). */
function rooted(...args: Parameters<typeof drawn>) {
  const d = drawn(...args);
  const root = new Group();
  root.rotation.x = Math.PI;
  root.add(d.view.group, d.marks.group, d.mass.group);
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

test("the lattice, the outlines and the marks never widen the box; a part with its loft off still counts", () => {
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
      d.mass,
      d.session.scene,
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
    d.mass,
    d.session.scene,
    d.root,
  );
  close(box, new Box3().setFromObject(d.view.parts.get("rudder_port")!.loft));
  expect(box.min.y).toBeGreaterThan(0); // port: -y body, +y view
  const rake = d.session.scene!.frames.find((f) => f.name === "rake_port")!;
  const pivot = boxOfThings(
    ["frames.rake_port"],
    d.view,
    d.mass,
    d.session.scene,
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
      d.mass,
      d.session.scene,
      d.root,
    ).isEmpty(),
  ).toBe(true);
});

test("the box of a point mass holds its ball; the box of the body holds the rings", () => {
  const d = rooted(undefined, "cat_mass");
  d.apply();
  const scene = d.session.scene!;
  const size = craftSize(d.view.parts, scene);
  const mass = scene.point_masses.find((m) => m.name === "rudder_mass_port")!;
  const r = ballRadius(mass.mass_kg, scene.mass.total.mass_kg, size);
  const ball = boxOfThings([mass.name], d.view, d.mass, scene, d.root);
  const [x, y, z] = mass.position_m;
  const centre = new Vector3(x, -y, -z); // view axes
  close(
    ball,
    new Box3(centre.clone().subScalar(r), centre.clone().addScalar(r)),
  );
  // the body: each ring of radius k about its axis through the total centre
  const body = boxOfThings([BODY], d.view, d.mass, scene, d.root);
  const { cg_m, axes, gyration_m } = scene.mass.total;
  const cg = new Vector3(cg_m[0], -cg_m[1], -cg_m[2]);
  for (let k = 0; k < 3; k += 1) {
    const axis = new Vector3(axes[k][0], -axes[k][1], -axes[k][2]);
    // a point of the ring: at right angles to the axis, k from the centre
    const across = new Vector3(0, 0, 1).cross(axis);
    if (across.lengthSq() < 1e-6) across.set(1, 0, 0).cross(axis);
    const point = cg.clone().addScaledVector(across.normalize(), gyration_m[k]);
    expect(body.distanceToPoint(point)).toBeLessThan(1e-6);
  }
  expect(body.containsPoint(cg)).toBe(true);
  // a shaft: the discs of its propellers (the MiniPOC)
  const minipoc = minipocScene().scene;
  const marks = new MassMarks();
  marks.sync(minipoc, 2);
  d.root.add(marks.group);
  d.root.updateMatrixWorld();
  const prop = minipoc.propellers.find((p) => p.signal === "shaft_port.speed")!;
  const shaft = boxOfThings(["shaft_port"], d.view, marks, minipoc, d.root);
  close(shaft, boxOfThings([prop.name], d.view, marks, minipoc, d.root));
  expect(shaft.isEmpty()).toBe(false);
  marks.dispose();
});
