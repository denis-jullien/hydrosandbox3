import { expect, test } from "vitest";
import { Ray, Vector3 } from "three/webgpu";
import { BODY, type SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { minipocScene } from "#lib/testing/crafts.ts";
import {
  ballRadius,
  beamSegment,
  bodyApart,
  discQuarters,
  MassMarks,
  marksOf,
  pickDistance,
  propellerDisc,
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
  expect(ballRadius(0.001, 70, 2)).toBeGreaterThanOrEqual(0.004 * 2);
  expect(ballRadius(200, 70, 2)).toBeLessThanOrEqual(0.08 * 2);
});

test("a ring has the radius of gyration, its centre at the centre of gravity, and its plane at right angles to its axis", () => {
  const { cg_m, axes, gyration_m } = scene.mass.total;
  for (let k = 0; k < 3; k += 1) {
    const ring = points(ringPoints(cg_m, axes[k], gyration_m[k], 48));
    expect(ring.length).toBe(48 * 2); // a start and an end for each segment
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

test("the disc of the centre of gravity has four quarters of its radius, two dark and two light", () => {
  const { dark, light } = discQuarters(0.05, 32);
  expect(dark.length).toBe(light.length);
  for (const p of points(dark).concat(points(light))) {
    expect(p.z).toBe(0); // in its own plane
    expect(p.length()).toBeLessThanOrEqual(0.05 + 1e-7);
  }
  // the first quarter is dark: x > 0 and y > 0 at its middle
  const tri = points(dark).slice(0, 3);
  const middle = tri[0].clone().add(tri[1]).add(tri[2]);
  expect(middle.x).toBeGreaterThan(0);
  expect(middle.y).toBeGreaterThan(0);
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
