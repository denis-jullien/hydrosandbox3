// The pick of the marks of the mass, of the radars and of the propellers: the simple shapes
// of a mark in its frame, and the distance along a ray to them. pick.ts uses it for the click
// and the hover. The shapes are the same as what mass_marks.ts draws: a sphere for a ball, a
// disc at right angles to the ray for a disc of the centre of gravity and for a puck (their
// radius is in pixels), a flat disc for a propeller, and a flat ring for a ring of gyration,
// RING_PICK_PX pixels on each side of its line (a gap of a dash is picked too). The beam line
// of a radar and the axis line of a propeller are not picked. A ball at the total centre of
// gravity is nearer on the ray than the disc of the total: it is picked.
import { Plane, Sphere, Vector3, type Object3D, type Ray } from "three/webgpu";
import type { Vec3 } from "./camera.ts";

/** The half width of the pick of a ring of gyration, CSS pixels: a click at more than this
 *  from the line of the ring goes through it to the part behind. */
export const RING_PICK_PX = 4;

/** A shape of the pick, in the frame of its mark (body axes at zero joint angles). `facing`: a
 *  disc that turns to the camera, with its radius in CSS pixels. */
export type PickShape =
  | { kind: "ball"; centre: Vec3; radius: number }
  | { kind: "facing"; centre: Vec3; radius_px: number }
  | { kind: "disc"; centre: Vec3; normal: Vec3; radius: number }
  | { kind: "ring"; centre: Vec3; normal: Vec3; radius: number };

/** The pick of a mark: its shapes, in the frame of the group `frame`. */
export type MarkPick = { frame: Object3D; shapes: readonly PickShape[] };

/** The picks of the marks by the key of their thing, and the size in metres of one CSS pixel
 *  at a point in view axes (for the tolerance of a ring). */
export type MarkPicks = {
  picks: ReadonlyMap<string, MarkPick>;
  pixel_m: (point: Vector3) => number;
};

/** The distance along `ray` (in the frame of the shape) to `shape`, or null. `pixel_m`: the
 *  size of one CSS pixel at the centre of the shape, metres. */
function shapeDistance(
  ray: Ray,
  shape: PickShape,
  pixel_m: number,
): number | null {
  const centre = new Vector3(...shape.centre);
  const point = new Vector3();
  if (shape.kind === "ball") {
    const hit = ray.intersectSphere(new Sphere(centre, shape.radius), point);
    return hit === null ? null : ray.origin.distanceTo(point);
  }
  if (shape.kind === "facing") {
    // a disc at right angles to the ray through its centre (it turns to the camera)
    const t = centre.clone().sub(ray.origin).dot(ray.direction);
    if (t < 0) return null;
    const radius = shape.radius_px * pixel_m;
    return ray.at(t, point).distanceTo(centre) <= radius ? t : null;
  }
  const plane = new Plane().setFromNormalAndCoplanarPoint(
    new Vector3(...shape.normal).normalize(),
    centre,
  );
  if (ray.intersectPlane(plane, point) === null) return null;
  const r = point.distanceTo(centre);
  const inside =
    shape.kind === "disc"
      ? r <= shape.radius
      : Math.abs(r - shape.radius) <= RING_PICK_PX * pixel_m;
  return inside ? ray.origin.distanceTo(point) : null;
}

/** The distance along `ray` (view axes) to the nearest shape of `pick`, or null. `pixel_m`:
 *  the size of one CSS pixel at a point in view axes; a ring takes RING_PICK_PX of them on each
 *  side of its line, and a disc that turns to the camera has its radius in them. The frame of
 *  the mark has no scale, so a distance in its frame is the same in view axes. The world
 *  matrices must be current. */
export function pickDistance(
  ray: Ray,
  pick: MarkPick,
  pixel_m: (point: Vector3) => number,
): number | null {
  const local = ray
    .clone()
    .applyMatrix4(pick.frame.matrixWorld.clone().invert());
  let best: number | null = null;
  for (const shape of pick.shapes) {
    const pixel =
      shape.kind === "ring" || shape.kind === "facing"
        ? pixel_m(pick.frame.localToWorld(new Vector3(...shape.centre)))
        : 0;
    const t = shapeDistance(local, shape, pixel);
    if (t !== null && (best === null || t < best)) best = t;
  }
  return best;
}
