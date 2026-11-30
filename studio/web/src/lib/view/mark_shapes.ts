// The shapes of the marks of the mass, of the radars and of the propellers (page redesign
// 13.2), as numbers only: the radius of the ball of a point mass, the segments of a ring with
// its dash, the triangles of a disc, the line of a beam and of a propeller axis, and the points
// that hold a shape. All in the axes of the caller (body axes at zero joint angles), metres or
// the unit of the radius that the caller gives. This file makes no object of three.js for the
// view, has no colour and no state: mass_marks.ts draws the shapes, mark_pick.ts picks them.
import { Vector3 } from "three/webgpu";
import type { Propeller, SceneRadar } from "#lib/link/protocol.ts";
import type { Vec3 } from "./camera.ts";
import type { Dash } from "./gyration.ts";

/** The constant `c` of the radius of a ball: `size_m * clamp(c * cbrt(mass / total), ...)`. */
export const BALL_SCALE = 0.1;
/** The least and the largest radius of a ball, as fractions of the size of the craft: a ball
 *  of 1 g can be seen and picked (a radius of 3 px or more when the craft is fitted in a
 *  window of 1280 x 800), and a ball heavier than the body is not larger than the craft. */
export const BALL_LEAST = 0.007;
export const BALL_MOST = 0.08;
/** The line on the axis of a propeller: this share of its diameter on each side of its
 *  centre. It is longer than the disc seen from the side. */
const AXIS_SHARE = 0.6;
/** The largest angle of one segment of a ring, radians (a ring of 0.4 m at 600 px for each
 *  metre: a chord of 13 px, 0.2 px from its arc). */
const RING_STEP = (2 * Math.PI) / 120;

/** The radius of the ball of a point mass of `mass_kg` in a craft of `total_kg` whose size is
 *  `size_m`: its volume is in proportion to its mass, between BALL_LEAST and BALL_MOST of the
 *  size. */
export function ballRadius(
  mass_kg: number,
  total_kg: number,
  size_m: number,
): number {
  const fraction = BALL_SCALE * Math.cbrt(mass_kg / total_kg);
  const clamped = Math.min(
    BALL_MOST,
    Math.max(BALL_LEAST, Number.isFinite(fraction) ? fraction : BALL_MOST),
  );
  return size_m * clamped;
}

/** Two unit vectors at right angles to `axis` and to each other. */
function across(axis: Vec3): [Vector3, Vector3] {
  const a = new Vector3(...axis).normalize();
  const helper =
    Math.abs(a.x) < 0.9 ? new Vector3(1, 0, 0) : new Vector3(0, 1, 0);
  const u = new Vector3().crossVectors(a, helper).normalize();
  const v = new Vector3().crossVectors(a, u);
  return [u, v];
}

/** The point at the angle `angle` of a circle of `radius` about `centre` in the plane of `u`
 *  and `v`. */
function onCircle(
  centre: Vec3,
  u: Vector3,
  v: Vector3,
  radius: number,
  angle: number,
): Vector3 {
  return new Vector3(...centre)
    .addScaledVector(u, radius * Math.cos(angle))
    .addScaledVector(v, radius * Math.sin(angle));
}

/** The segments of a ring of `radius_m` about `axis` through `centre`, with the dash `dash`
 *  (gyration.ts): six numbers for each segment, as LineBatch takes them. Each drawn part of
 *  each period is an arc in segments of RING_STEP or less. */
export function ringPoints(
  centre: Vec3,
  axis: Vec3,
  radius_m: number,
  dash: Dash,
): Float32Array {
  const [u, v] = across(axis);
  const period = (2 * Math.PI) / dash.periods;
  const out: number[] = [];
  for (let k = 0; k < dash.periods; k += 1) {
    for (const [start, end] of dash.arcs) {
      const from = (k + start) * period;
      const steps = Math.max(
        1,
        Math.ceil(((end - start) * period) / RING_STEP),
      );
      const step = ((end - start) * period) / steps;
      for (let j = 0; j < steps; j += 1) {
        const p = onCircle(centre, u, v, radius_m, from + j * step);
        const q = onCircle(centre, u, v, radius_m, from + (j + 1) * step);
        out.push(p.x, p.y, p.z, q.x, q.y, q.z);
      }
    }
  }
  return new Float32Array(out);
}

/** The dash of a full line. */
export const FULL: Dash = { periods: 1, arcs: [[0, 1]] };

/** The triangles of the two light quarters of a disc of `radius` in its own plane (z = 0)
 *  about its centre (the origin): the second and the fourth quarter. The first and the third
 *  are dark: the ink disc under them. The mark puts the disc at its centre and turns it to the
 *  camera. */
export function lightQuarters(radius: number, segments: number): Float32Array {
  const steps = Math.max(1, Math.round(segments / 4));
  const out = new Float32Array(2 * steps * 9);
  [1, 3].forEach((quarter, n) => {
    for (let k = 0; k < steps; k += 1) {
      const a = ((quarter + k / steps) * Math.PI) / 2;
      const b = ((quarter + (k + 1) / steps) * Math.PI) / 2;
      out.set(
        [
          0,
          0,
          0,
          radius * Math.cos(a),
          radius * Math.sin(a),
          0,
          radius * Math.cos(b),
          radius * Math.sin(b),
          0,
        ],
        (n * steps + k) * 9,
      );
    }
  });
  return out;
}

/** The triangles of a hollow disc (a flat ring from `inner_m` to `outer_m`) in its own plane
 *  (z = 0) about the origin. */
export function hollowDisc(
  inner_m: number,
  outer_m: number,
  segments: number,
): Float32Array {
  const at = (r: number, k: number) => {
    const a = (2 * Math.PI * k) / segments;
    return [r * Math.cos(a), r * Math.sin(a), 0];
  };
  const out: number[] = [];
  for (let k = 0; k < segments; k += 1) {
    const [i0, o0] = [at(inner_m, k), at(outer_m, k)];
    const [i1, o1] = [at(inner_m, k + 1), at(outer_m, k + 1)];
    out.push(...i0, ...o0, ...o1, ...i0, ...o1, ...i1);
  }
  return new Float32Array(out);
}

/** The beam line of a radar: from its place, `length_m` along its unit beam direction. */
export function beamSegment(radar: SceneRadar, length_m: number): Float32Array {
  const start = new Vector3(...radar.position_m);
  const end = start
    .clone()
    .addScaledVector(new Vector3(...radar.boresight).normalize(), length_m);
  return new Float32Array([...start.toArray(), ...end.toArray()]);
}

/** The triangles of the disc of a propeller: a fan about its centre, of its diameter, at right
 *  angles to its axis. The propeller must have a diameter. */
export function propellerDisc(
  propeller: Propeller,
  segments: number,
): Float32Array {
  const [u, v] = across(propeller.axis);
  const radius = propeller.diameter_m! / 2;
  const out = new Float32Array(segments * 9);
  for (let k = 0; k < segments; k += 1) {
    const a = onCircle(
      propeller.centre_m,
      u,
      v,
      radius,
      (2 * Math.PI * k) / segments,
    );
    const b = onCircle(
      propeller.centre_m,
      u,
      v,
      radius,
      (2 * Math.PI * (k + 1)) / segments,
    );
    out.set([...propeller.centre_m, a.x, a.y, a.z, b.x, b.y, b.z], k * 9);
  }
  return out;
}

/** The line on the axis of a propeller: through its centre, AXIS_SHARE of its diameter on each
 *  side. The propeller must have a diameter. */
export function propellerAxis(propeller: Propeller): Float32Array {
  const centre = new Vector3(...propeller.centre_m);
  const half = new Vector3(...propeller.axis)
    .normalize()
    .multiplyScalar(AXIS_SHARE * propeller.diameter_m!);
  return new Float32Array([
    ...centre.clone().sub(half).toArray(),
    ...centre.clone().add(half).toArray(),
  ]);
}

/** The ends of the segments `segments` (six numbers for each), as points. */
export function endsOf(segments: Float32Array): Vec3[] {
  const points: Vec3[] = [];
  for (let k = 0; k < segments.length; k += 3)
    points.push([segments[k], segments[k + 1], segments[k + 2]]);
  return points;
}

/** The eight corners of the box of a sphere of `radius` about `centre`. */
export function ballCorners([x, y, z]: Vec3, radius: number): Vec3[] {
  return [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [
    x + (k & 1 ? radius : -radius),
    y + (k & 2 ? radius : -radius),
    z + (k & 4 ? radius : -radius),
  ]);
}
