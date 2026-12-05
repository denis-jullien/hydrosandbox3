import { expect, test } from "vitest";
import { Color, Vector3, type Object3D } from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import { BODY, type SceneMessage } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene, type CraftScene } from "./sets.ts";
import {
  basis,
  project,
  START_VIEW,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { RING_SIGNS } from "./gyration.ts";
import { LINE_STYLES } from "./lines.ts";
import { ballRadius, propellerAxis, ringPoints } from "./mark_shapes.ts";
import {
  BODY_DISC_PX,
  bodyApart,
  CG_DISC_PX,
  MARK_COLOURS,
  MassMarks,
  marksOf,
  PUCK_PX,
} from "./mass_marks.ts";

const scene = craftScene(recordedOf("small", "scene"));

/** The points of a flat array of numbers, three by three. */
function points(values: Float32Array): Vector3[] {
  const found: Vector3[] = [];
  for (let k = 0; k < values.length; k += 3)
    found.push(new Vector3(values[k], values[k + 1], values[k + 2]));
  return found;
}

test("the marks draw ring k with the sign k: its colour and its dash, a thin line on a light casing", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  const { cg_m, axes, gyration_m } = scene.mass!.total;
  const body = marks.objects.get(BODY)!;
  for (let k = 0; k < 3; k += 1) {
    const ring = body.getObjectByName(`ring:${k + 1}`) as LineSegments2;
    const casing = body.getObjectByName(
      `ring:${k + 1}:casing`,
    ) as LineSegments2;
    const count =
      ringPoints(cg_m, axes[k], gyration_m[k], RING_SIGNS[k].dash).length / 6;
    expect(ring.geometry.instanceCount).toBe(count);
    expect(casing.geometry.instanceCount).toBe(count);
    expect(ring.material.color.equals(new Color(MARK_COLOURS.rings[k]))).toBe(
      true,
    );
    expect(ring.material.linewidth).toBe(LINE_STYLES.mark.width);
    expect(casing.material.linewidth).toBe(LINE_STYLES.mark_casing.width);
    expect(casing.material.color.equals(new Color(MARK_COLOURS.light))).toBe(
      true,
    );
    expect(ring.material.depthTest).toBe(false); // over the lofts
    expect(casing.renderOrder).toBeLessThan(ring.renderOrder);
  }
  marks.dispose();
});

/** The radius on the screen (CSS pixels) of a mark of a fixed size: the object is made for a
 *  radius of `px` units, and its scale is metres for each unit. */
function radiusOnScreen(
  object: Object3D,
  px: number,
  view: ViewState,
  window: { w: number; h: number },
): number {
  const at = object.getWorldPosition(new Vector3());
  const centre: Vec3 = [at.x, at.y, at.z];
  const { right } = basis(view);
  const edge = centre.map(
    (v, k) => v + right[k] * px * object.scale.x,
  ) as unknown as Vec3;
  const a = project(centre, view, window);
  const b = project(edge, view, window);
  return Math.hypot(b.x - a.x, b.y - a.y);
}

test("the disc of the total, the hollow disc of the body and the puck of a radar have the same size on the screen at two zooms, with both cameras; the hollow disc is smaller", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const window = { w: 1600, h: 900 };
  const [x, y, z] = scene.mass!.total.cg_m;
  expect(BODY_DISC_PX).toBeLessThan(CG_DISC_PX);
  for (const ortho of [false, true]) {
    for (const d of [1, 10]) {
      const view: ViewState = {
        ...START_VIEW,
        ortho,
        orthoHeight: d,
        target: [x, y, z],
        position: [x + d, y, z],
      };
      marks.scaleToScreen(view, window);
      expect(
        radiusOnScreen(marks.total!, CG_DISC_PX, view, window),
      ).toBeCloseTo(CG_DISC_PX, 6);
      expect(
        radiusOnScreen(marks.hollow!, BODY_DISC_PX, view, window),
      ).toBeCloseTo(BODY_DISC_PX, 6);
      const puck = marks.objects.get("radar")!.getObjectByName("puck")!;
      expect(radiusOnScreen(puck, PUCK_PX, view, window)).toBeCloseTo(
        PUCK_PX,
        6,
      );
    }
  }
  marks.dispose();
});

test("the hollow disc of the body is not made when the body is at the total centre", () => {
  // the small craft: the body is 18.6 mm from the total centre
  expect(bodyApart(scene.mass!)).toBe(true);
  const total = scene.mass!.total.cg_m;
  const near = {
    ...scene.mass!,
    body: {
      ...scene.mass!.body,
      cg_m: [total[0] + 0.0009, total[1], total[2]] as [number, number, number],
    },
  };
  expect(bodyApart(near)).toBe(false); // within 1 mm
  const marks = new MassMarks();
  marks.sync({ ...scene, mass: near }, 2);
  expect(marks.hollow).toBe(null);
  marks.sync(scene, 2);
  expect(marks.hollow).not.toBe(null);
  marks.dispose();
});

test("the short line of a propeller is on its axis, through its centre, longer than its diameter", () => {
  const propeller = recordedOf("minipoc", "scene").propellers[0];
  const [start, end] = points(propellerAxis(propeller));
  const centre = new Vector3(...propeller.centre_m);
  const axis = new Vector3(...propeller.axis).normalize();
  expect(
    start.clone().add(end).multiplyScalar(0.5).distanceTo(centre),
  ).toBeLessThan(1e-6);
  const along = end.clone().sub(start);
  expect(Math.abs(along.clone().normalize().dot(axis))).toBeCloseTo(1, 6);
  expect(along.length()).toBeGreaterThan(propeller.diameter_m!);
  expect(along.length()).toBeLessThan(2 * propeller.diameter_m!);
  // the mark: a rim and the axis as lines on a casing, and a light disc
  const marks = new MassMarks();
  marks.sync(craftScene(recordedOf("minipoc", "scene")), 2);
  const mark = marks.objects.get(propeller.name)!;
  const lines = mark.getObjectByName("rim") as LineSegments2;
  expect(lines.geometry.instanceCount).toBeGreaterThan(24); // the rim and one segment
  expect(mark.getObjectByName("rim:casing")).toBeDefined();
  expect(mark.getObjectByName("disc")).toBeDefined();
  marks.dispose();
});

test("each item has a mark, and each mark is in the group of its frame; a number that is not finite gives no mark and no error", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  expect([...marks.objects.keys()].sort()).toEqual(
    [BODY, "ballast", "prop", "radar"].sort(),
  );
  expect(marks.objects.get("ballast")!.parent!.name).toBe("frame:body");
  expect(marks.objects.get("radar")!.parent!.name).toBe("frame:body");
  // a point mass on a joint is in the group of the frame of the joint
  const moved = {
    ...scene,
    point_masses: [{ ...scene.point_masses[0], frame: "rake" }],
  } as CraftScene;
  marks.sync(moved, 2);
  expect(marks.objects.get("ballast")!.parent!.name).toBe("frame:rake");
  const broken = {
    ...scene,
    point_masses: [{ ...scene.point_masses[0], position_m: [null, 0, 0] }],
    radars: [{ ...scene.radars[0], boresight: [0, 0, null] }],
  } as unknown as CraftScene;
  expect([...marksOf(broken).keys()].sort()).toEqual([BODY, "prop"].sort());
  marks.sync(broken, 2);
  expect([...marks.objects.keys()].sort()).toEqual([BODY, "prop"].sort());
  marks.sync(null, 2);
  expect(marks.objects.size).toBe(0);
  marks.dispose();
});

test("a chosen mark has the selection colour; the rings keep their colours", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  const accent = new Color(MARK_COLOURS.selection);
  const colourOf = (object: Object3D) =>
    (object as unknown as { material: { color: Color } }).material.color;
  const name = scene.point_masses[0].name;
  const ball = marks.objects.get(name)!.getObjectByName("ball")!;
  expect(colourOf(ball).equals(new Color(MARK_COLOURS.pointMass))).toBe(true);
  expect(marks.choose(name, true)).toBe(true);
  expect(marks.choose(name, true)).toBe(false); // no change
  expect(colourOf(ball).equals(accent)).toBe(true);
  expect(marks.choose(name, false)).toBe(true);
  expect(colourOf(ball).equals(new Color(MARK_COLOURS.pointMass))).toBe(true);
  // the body: the disc of the total and the hollow disc; not the rings
  const body = marks.objects.get(BODY)!;
  const ink = body.getObjectByName("total:ink")!;
  const ring = body.getObjectByName("ring:1")!;
  expect(marks.choose(BODY, true)).toBe(true);
  expect(colourOf(ink).equals(accent)).toBe(true);
  expect(colourOf(body.getObjectByName("hollow:ink")!).equals(accent)).toBe(
    true,
  );
  expect(colourOf(ring).equals(new Color(MARK_COLOURS.rings[0]))).toBe(true);
  // a radar: its puck, and its beam as the outline of a selection (3 px on a casing of 5 px)
  const radar = marks.objects.get("radar")!;
  const beam = radar.getObjectByName("beam") as LineSegments2;
  const casing = radar.getObjectByName("beam:casing") as LineSegments2;
  expect(beam.material.linewidth).toBe(LINE_STYLES.mark.width);
  marks.choose("radar", true);
  expect(colourOf(radar.getObjectByName("puck:body")!).equals(accent)).toBe(
    true,
  );
  expect(beam.material.color.equals(accent)).toBe(true);
  expect(beam.material.linewidth).toBe(LINE_STYLES.selection.width);
  expect(casing.material.linewidth).toBe(LINE_STYLES.casing.width);
  expect(marks.choose("no such thing", true)).toBe(false);
  // a new sync keeps no old choice
  marks.sync(null, 2);
  marks.sync(scene, 2);
  expect(
    colourOf(marks.objects.get(BODY)!.getObjectByName("total:ink")!).equals(
      new Color(MARK_COLOURS.mass),
    ),
  ).toBe(true);
  marks.dispose();
});

test("the anchor of a mark for its label: its place and its room; the hollow disc of the body is another mark of the body, which the label of the total must not hide", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const body = marks.anchorOf(BODY)!;
  expect(body.point.toArray()).toEqual(scene.mass!.total.cg_m);
  expect(body.clear.m).toBe(0);
  expect(body.clear.px).toBeGreaterThan(CG_DISC_PX); // the disc and its casing
  expect(body.others).toHaveLength(1);
  expect(body.others[0].point.toArray()).toEqual(scene.mass!.body.cg_m);
  expect(body.others[0].clear.px).toBeGreaterThan(BODY_DISC_PX);
  // a ball: its radius in metres and the half width of its edge in pixels
  const mass = scene.point_masses[0];
  const ball = marks.anchorOf(mass.name)!;
  expect(ball.point.toArray()).toEqual(mass.position_m);
  expect(ball.clear.m).toBe(
    ballRadius(mass.mass_kg, scene.mass!.total.mass_kg, 2),
  );
  expect(ball.others).toEqual([]);
  expect(marks.anchorOf("no such thing")).toBeNull();
  // the body at the total: no hollow disc, no other mark
  const total = scene.mass!.total.cg_m;
  marks.sync(
    {
      ...scene,
      mass: { ...scene.mass!, body: { ...scene.mass!.body, cg_m: total } },
    },
    2,
  );
  expect(marks.anchorOf(BODY)!.others).toEqual([]);
  marks.dispose();
});
