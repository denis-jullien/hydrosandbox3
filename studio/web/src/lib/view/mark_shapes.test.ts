import { expect, test } from "vitest";
import { Box3, Vector3 } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import { fit, metresPerPixel, preset, START_VIEW } from "./camera.ts";
import { drawnShare, RING_SIGNS } from "./gyration.ts";
import {
  BALL_LEAST,
  BALL_MOST,
  ballRadius,
  beamSegment,
  lightQuarters,
  propellerDisc,
  ringPoints,
} from "./mark_shapes.ts";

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
