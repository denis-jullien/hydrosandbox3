import { expect, test } from "vitest";
import { Box3, Color, Ray, Vector3, type Object3D } from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import { BODY, type SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import {
  basis,
  fit,
  metresPerPixel,
  preset,
  project,
  START_VIEW,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { drawnShare, RING_SIGNS } from "./gyration.ts";
import { LINE_STYLES } from "./lines.ts";
import {
  BALL_LEAST,
  BALL_MOST,
  ballRadius,
  beamSegment,
  BODY_DISC_PX,
  bodyApart,
  CG_DISC_PX,
  lightQuarters,
  MARK_COLOURS,
  MassMarks,
  marksOf,
  pickDistance,
  propellerAxis,
  propellerDisc,
  PUCK_PX,
  ringPoints,
} from "./mass_marks.ts";

const scene = recorded("cat_mass").find((r) => r.message.type === "scene")!
  .message as SceneMessage;

/** The points of a flat array of numbers, three by three. */
function points(values: Float32Array): Vector3[] {
  const found: Vector3[] = [];
  for (let k = 0; k < values.length; k += 3)
    found.push(new Vector3(values[k], values[k + 1], values[k + 2]));
  return found;
}

test("the volume of a ball is in proportion to its mass", () => {
  const a = ballRadius(1, 70, 2),
    b = ballRadius(8, 70, 2);
  expect(b / a).toBeCloseTo(2, 6); // 8 times the mass, 2 times the radius
});

test("a ball of 1 g can be seen and a ball heavier than the body is not larger than the craft", () => {
  expect(ballRadius(0.001, 70, 2)).toBe(BALL_LEAST * 2);
  expect(ballRadius(200, 70, 2)).toBe(BALL_MOST * 2);
});

test("a ring has the radius of gyration, its centre at the centre of gravity, and its plane at right angles to its axis", () => {
  const { cg_m, axes, gyration_m } = scene.mass.total;
  for (let k = 0; k < 3; k += 1) {
    const ring = points(
      ringPoints(cg_m, axes[k], gyration_m[k], RING_SIGNS[k].dash),
    );
    const centre = new Vector3(...cg_m);
    const axis = new Vector3(...axes[k]);
    const mean = new Vector3();
    for (const p of ring) {
      const r = p.clone().sub(centre);
      expect(r.length()).toBeCloseTo(gyration_m[k], 6);
      expect(r.dot(axis)).toBeCloseTo(0, 6);
      mean.add(p);
    }
    mean.divideScalar(ring.length);
    expect(mean.distanceTo(centre)).toBeLessThan(1e-6);
  }
});

test("the light quarters of the disc of the centre of gravity are the second and the fourth quarter of its radius", () => {
  const light = points(lightQuarters(8, 32));
  expect(light.length).toBe(2 * 8 * 3); // two quarters, 8 triangles each
  for (const p of light) {
    expect(p.z).toBe(0); // in its own plane
    expect(p.length()).toBeLessThanOrEqual(8 + 1e-6);
  }
  // the middle of each triangle is in the second or in the fourth quarter: x y < 0
  for (let k = 0; k < light.length; k += 3) {
    const middle = light[k]
      .clone()
      .add(light[k + 1])
      .add(light[k + 2]);
    expect(middle.x * middle.y).toBeLessThan(0);
  }
});

/** The length of each segment of a ring and the angle of its start about `axis`. */
function segmentsOf(values: Float32Array) {
  const ends = points(values);
  const found: { length: number; gapBefore: number }[] = [];
  for (let k = 0; k < ends.length; k += 2) {
    const before = ends[(k - 1 + ends.length) % ends.length];
    found.push({
      length: ends[k].distanceTo(ends[k + 1]),
      gapBefore: before.distanceTo(ends[k]),
    });
  }
  return found;
}

test("each ring has its own dash: ring 1 is a full line, ring 2 has equal dashes, ring 3 a long dash and a dot", () => {
  const { cg_m, axes } = scene.mass.total;
  const radius = 0.4;
  const round = 2 * Math.PI * radius;
  const rings = RING_SIGNS.map(({ dash }) =>
    segmentsOf(ringPoints(cg_m, axes[0], radius, dash)),
  );
  const drawn = rings.map(
    (ring) => ring.reduce((sum, s) => sum + s.length, 0) / round,
  );
  /** The count of the drawn parts: the starts that come after a gap. */
  const parts = rings.map(
    (ring) => ring.filter((s) => s.gapBefore > 1e-6).length,
  );
  // the chords are a little shorter than their arcs
  RING_SIGNS.forEach(({ dash }, k) => {
    expect(drawn[k]).toBeGreaterThan(drawnShare(dash) * 0.998);
    expect(drawn[k]).toBeLessThanOrEqual(drawnShare(dash) + 1e-6);
  });
  expect(parts[0]).toBe(0); // a closed line: no gap
  expect(parts[1]).toBe(RING_SIGNS[1].dash.periods); // one dash in each period
  expect(parts[2]).toBe(2 * RING_SIGNS[2].dash.periods); // a long dash and a dot
  // a period of each dash is 8 px or more at a radius of 100 px on the screen: it reads
  for (const { dash } of RING_SIGNS.slice(1))
    expect((2 * Math.PI * 100) / dash.periods).toBeGreaterThanOrEqual(8);
});

test("the marks draw ring k with the sign k: its colour and its dash, a thin line on a light casing", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  const { cg_m, axes, gyration_m } = scene.mass.total;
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
  const [x, y, z] = scene.mass.total.cg_m;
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

test("a ball of 1 g can be seen and picked on the screen when the craft is fitted, and a ball of 200 kg is smaller than the craft (Review Focus 5)", () => {
  const size = 2.2; // the catamaran
  const window = { w: 1280, h: 800 };
  const free = { x: 620, y: 150, w: 640, h: 620 }; // right of the tree and the panel card
  const half = size / 2;
  const craft = new Box3(
    new Vector3(-half, -half / 2, -half / 2),
    new Vector3(half, half / 2, half / 2),
  );
  const view = fit(craft, preset("three_quarter", START_VIEW), window, free);
  const pixel = metresPerPixel([0, 0, 0], view, window);
  const least = ballRadius(0.001, 70, size) / pixel;
  const most = ballRadius(200, 70, size) / pixel;
  expect(least).toBeGreaterThanOrEqual(3); // a dot of 6 px or more
  expect(most * 2).toBeLessThan(size / pixel / 4); // less than a quarter of the craft
  expect(most).toBeGreaterThan(4 * least); // the heavy ball reads as heavy
});

test("the hollow disc of the body is not made when the body is at the total centre", () => {
  // cat_mass: the body is 9.8 mm from the total centre
  expect(bodyApart(scene.mass)).toBe(true);
  const total = scene.mass.total.cg_m;
  const near = {
    ...scene.mass,
    body: {
      ...scene.mass.body,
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

test("the beam line starts at the radar and goes along its boresight", () => {
  const radar = scene.radars[0];
  const [start, end] = points(beamSegment(radar, 0.5));
  expect(start.toArray()).toEqual(radar.position_m.map(Math.fround));
  const along = end.clone().sub(start);
  expect(along.length()).toBeCloseTo(0.5, 6);
  expect(along.normalize().dot(new Vector3(...radar.boresight))).toBeCloseTo(
    1,
    6,
  );
});

test("the short line of a propeller is on its axis, through its centre, longer than its diameter", () => {
  const propeller = minipocScene().scene.propellers[0];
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
  marks.sync(minipocScene().scene, 2);
  const mark = marks.objects.get(propeller.name)!;
  const lines = mark.getObjectByName("rim") as LineSegments2;
  expect(lines.geometry.instanceCount).toBeGreaterThan(24); // the rim and one segment
  expect(mark.getObjectByName("rim:casing")).toBeDefined();
  expect(mark.getObjectByName("disc")).toBeDefined();
  marks.dispose();
});

test("the disc of a propeller has its diameter, on its axis, through its centre", () => {
  const propeller = minipocScene().scene.propellers[0];
  const disc = points(propellerDisc(propeller, 24));
  expect(disc.length).toBe(24 * 3); // a fan of triangles
  const centre = new Vector3(...propeller.centre_m);
  const axis = new Vector3(...propeller.axis);
  let largest = 0;
  for (const p of disc) {
    const r = p.clone().sub(centre);
    expect(r.dot(axis)).toBeCloseTo(0, 6);
    largest = Math.max(largest, r.length());
  }
  expect(largest).toBeCloseTo(propeller.diameter_m! / 2, 6);
});

test("each item has a mark, and each mark is in the group of its frame; a number that is not finite gives no mark and no error", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  expect([...marks.objects.keys()].sort()).toEqual(
    [BODY, "radar", "rudder_mass_port", "rudder_mass_stbd"].sort(),
  );
  expect(marks.objects.get("rudder_mass_port")!.parent!.name).toBe(
    "frame:rake_port",
  );
  expect(marks.objects.get("radar")!.parent!.name).toBe("frame:body");
  const broken = {
    ...scene,
    point_masses: [
      { ...scene.point_masses[0], position_m: [null, 0, 0] },
      scene.point_masses[1],
    ],
    radars: [{ ...scene.radars[0], boresight: [0, 0, null] }],
  } as unknown as SceneMessage;
  expect([...marksOf(broken).keys()].sort()).toEqual(
    [BODY, "rudder_mass_port"].sort(),
  );
  marks.sync(broken, 2);
  expect([...marks.objects.keys()].sort()).toEqual(
    [BODY, "rudder_mass_port"].sort(),
  );
  marks.sync(null, 2);
  expect(marks.objects.size).toBe(0);
  marks.dispose();
});

test("the pick of a mark: a ray through the ball gives its near side; a ray that misses gives null", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const mass = scene.point_masses[1];
  const r = ballRadius(mass.mass_kg, scene.mass.total.mass_kg, 2);
  const [x, y, z] = mass.position_m;
  const ray = new Ray(new Vector3(x, y - 1, z), new Vector3(0, 1, 0));
  const pick = marks.picks.get(mass.name)!;
  expect(pickDistance(ray, pick, () => 0.001)).toBeCloseTo(1 - r, 6);
  const away = new Ray(new Vector3(x + 1, y - 1, z), new Vector3(0, 1, 0));
  expect(pickDistance(away, pick, () => 0.001)).toBe(null);
  marks.dispose();
});

test("the discs of the centre of gravity and the puck are picked by their size on the screen", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const [x, y, z] = scene.mass.total.cg_m;
  // only the disc of the total: the rings are far, the hollow disc is under it
  const pick = {
    frame: marks.picks.get(BODY)!.frame,
    shapes: marks.picks.get(BODY)!.shapes.slice(0, 1),
  };
  expect(pick.shapes[0]).toEqual({
    kind: "facing",
    centre: scene.mass.total.cg_m,
    radius_px: CG_DISC_PX,
  });
  for (const pixel of [0.001, 0.01]) {
    const at = (px: number) =>
      new Ray(new Vector3(x + px * pixel, y - 1, z), new Vector3(0, 1, 0));
    expect(pickDistance(at(0.8 * CG_DISC_PX), pick, () => pixel)).toBeCloseTo(
      1,
      6,
    );
    expect(pickDistance(at(1.2 * CG_DISC_PX), pick, () => pixel)).toBe(null);
  }
  const radar = scene.radars[0];
  expect(marks.picks.get(radar.name)!.shapes).toEqual([
    { kind: "facing", centre: radar.position_m, radius_px: PUCK_PX },
  ]);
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
  expect(body.point.toArray()).toEqual(scene.mass.total.cg_m);
  expect(body.clear.m).toBe(0);
  expect(body.clear.px).toBeGreaterThan(CG_DISC_PX); // the disc and its casing
  expect(body.others).toHaveLength(1);
  expect(body.others[0].point.toArray()).toEqual(scene.mass.body.cg_m);
  expect(body.others[0].clear.px).toBeGreaterThan(BODY_DISC_PX);
  // a ball: its radius in metres and the half width of its edge in pixels
  const mass = scene.point_masses[0];
  const ball = marks.anchorOf(mass.name)!;
  expect(ball.point.toArray()).toEqual(mass.position_m);
  expect(ball.clear.m).toBe(
    ballRadius(mass.mass_kg, scene.mass.total.mass_kg, 2),
  );
  expect(ball.others).toEqual([]);
  expect(marks.anchorOf("no such thing")).toBeNull();
  // the body at the total: no hollow disc, no other mark
  const total = scene.mass.total.cg_m;
  marks.sync(
    {
      ...scene,
      mass: { ...scene.mass, body: { ...scene.mass.body, cg_m: total } },
    },
    2,
  );
  expect(marks.anchorOf(BODY)!.others).toEqual([]);
  marks.dispose();
});
