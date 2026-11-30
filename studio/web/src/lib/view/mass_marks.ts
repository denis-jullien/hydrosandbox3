// The marks of the mass, of the radars and of the propellers (page redesign 13.2), from the
// `scene` message, in body axes at zero joint angles:
//   - the total centre of gravity: a disc in four quarters, two dark and two light;
//   - the body alone: a smaller hollow disc, only when it is more than 1 mm from the total;
//   - the inertia: three rings through the total centre of gravity, one about each principal
//     axis, each with the radius of gyration about that axis (a hoop of that radius with all the
//     mass has the same inertia about that axis: norton1999 section 10.7);
//   - a point mass: a ball whose volume is in proportion to its mass;
//   - a radar: a puck and a line along its beam direction;
//   - a propeller: a disc of its diameter on its axis.
// The page computes no mass number: each place, radius and axis is a number of the message. The
// size of a ball, of a disc of the centre of gravity, of a puck and of the beam line is a
// fraction of the size of the craft. An item with a number that is not finite (null in the
// message) has no mark. The two discs and the three rings have the thing of the body (`BODY`).
//
// Each mark is in the group of its frame (the frame of the item; the marks of the totals are in
// the root frame), so that it moves with its frame. At zero joint angles each frame group has
// no transform: the numbers are in body axes. The marks are drawn over the lofts and the ghost
// (no depth test, drawn last), as the marks of the frames (marks.ts). The two discs turn to the
// camera before each frame (`faceCamera`).
//
// The pick (pick.ts) uses simple shapes in the frame of each mark: a sphere for a ball and for a
// puck, a disc at right angles to the ray for a disc of the centre of gravity (it turns to the
// camera), a flat disc for a propeller, and a flat ring for a ring of gyration, RING_PICK_PX
// pixels on each side of its line. The beam line of a radar is not picked: its puck is. A ball
// at the total centre of gravity is nearer on the ray than the disc of the total: it is picked,
// and it is drawn after the discs.
import {
  Box3,
  BufferAttribute,
  BufferGeometry,
  Color,
  CylinderGeometry,
  DoubleSide,
  Group,
  Mesh,
  MeshBasicNodeMaterial,
  Plane,
  Quaternion,
  Ray,
  Sphere,
  SphereGeometry,
  Vector3,
  type ColorRepresentation,
  type Object3D,
} from "three/webgpu";
import {
  BODY,
  type Propeller,
  type SceneMass,
  type SceneMessage,
  type SceneRadar,
} from "#lib/link/protocol.ts";
import type { Vec3 } from "./camera.ts";
import type { LineBatch } from "./lines.ts";
import { MARK_ORDER, markLines } from "./marks.ts";
import type { PartObjects } from "./parts.ts";

/** The constant `c` of the radius of a ball: `size_m * clamp(c * cbrt(mass / total), ...)`. */
export const BALL_SCALE = 0.1;
/** The least and the largest radius of a ball, as fractions of the size of the craft: a ball
 *  of 1 g can be seen, and a ball heavier than the body is not larger than the craft. */
export const BALL_LEAST = 0.004;
export const BALL_MOST = 0.08;
/** The radius of the disc of the total centre of gravity, a fraction of the size of the craft;
 *  the hollow disc of the body is smaller. */
const DISC_SIZE = 0.03;
const BODY_DISC = 0.7;
/** The radius of the puck of a radar and the length of its beam line, fractions of the size. */
const PUCK_SIZE = 0.012;
const BEAM_SIZE = 0.15;
/** The body is "at the total" when its centre of gravity is nearer than this, metres. */
const APART_M = 0.001;
/** The least size of the craft for the marks, metres (a scene with no part and one point). */
const LEAST_SIZE_M = 0.1;
/** The half width of the pick of a ring of gyration, CSS pixels: a click at more than this
 *  from the line of the ring goes through it to the part behind. */
export const RING_PICK_PX = 4;
const RING_SEGMENTS = 96;
const DISC_SEGMENTS = 48;

/** The kind of a mark: of the mass (the body, a point mass), of a radar, of a propeller. */
export type MarkKind = "mass" | "radar" | "propeller";

/** A shape of the pick, in the frame of its mark (body axes at zero joint angles). */
export type PickShape =
  | { kind: "ball"; centre: Vec3; radius: number }
  | { kind: "facing"; centre: Vec3; radius: number }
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

const finite = (...values: unknown[]): boolean =>
  values.every((v) => typeof v === "number" && Number.isFinite(v));
const finiteVector = (v: readonly unknown[] | null | undefined): boolean =>
  Array.isArray(v) && v.length === 3 && finite(...v);
/** A vector that is finite and not zero (an axis, a direction). */
const direction = (v: readonly unknown[] | null | undefined): boolean =>
  finiteVector(v) && Math.hypot(...(v as number[])) > 0;

/** Each item of the scene that has a kind of mark, by its thing: the body, each point mass,
 *  each radar, each propeller (also one with a number that is not finite). */
export function itemsOf(scene: SceneMessage | null): Map<string, MarkKind> {
  const items = new Map<string, MarkKind>();
  if (scene === null) return items;
  items.set(BODY, "mass");
  for (const m of scene.point_masses) items.set(m.name, "mass");
  for (const r of scene.radars) items.set(r.name, "radar");
  for (const p of scene.propellers) items.set(p.name, "propeller");
  return items;
}

/** The items of the scene that have a mark: those whose numbers are finite. */
export function marksOf(scene: SceneMessage | null): Map<string, MarkKind> {
  const marks = new Map<string, MarkKind>();
  if (scene === null) return marks;
  const total = scene.mass.total;
  const totalOk = finite(total.mass_kg) && finiteVector(total.cg_m);
  if (totalOk) marks.set(BODY, "mass");
  for (const m of scene.point_masses)
    if (totalOk && finite(m.mass_kg) && finiteVector(m.position_m))
      marks.set(m.name, "mass");
  for (const r of scene.radars)
    if (finiteVector(r.position_m) && direction(r.boresight))
      marks.set(r.name, "radar");
  for (const p of scene.propellers)
    if (
      finiteVector(p.centre_m) &&
      direction(p.axis) &&
      finite(p.diameter_m) &&
      p.diameter_m! > 0
    )
      marks.set(p.name, "propeller");
  return marks;
}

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

/** The segments of a ring of `radius_m` about `axis` through `centre` (six numbers for each
 *  segment, as LineBatch takes them). */
export function ringPoints(
  centre: Vec3,
  axis: Vec3,
  radius_m: number,
  segments: number,
): Float32Array {
  const [u, v] = across(axis);
  const out = new Float32Array(segments * 6);
  for (let k = 0; k < segments; k += 1) {
    const a = onCircle(centre, u, v, radius_m, (2 * Math.PI * k) / segments);
    const b = onCircle(
      centre,
      u,
      v,
      radius_m,
      (2 * Math.PI * (k + 1)) / segments,
    );
    out.set([a.x, a.y, a.z, b.x, b.y, b.z], k * 6);
  }
  return out;
}

/** The triangles of a disc of `radius_m` in four quarters, in its own plane (z = 0) about its
 *  centre (the origin): the first and the third quarter are dark, the second and the fourth
 *  light. The mark puts it at its centre and turns it to the camera. */
export function discQuarters(
  radius_m: number,
  segments: number,
): { dark: Float32Array; light: Float32Array } {
  const steps = Math.max(1, Math.round(segments / 4));
  const quarter = (j: number) => {
    const out = new Float32Array(steps * 9);
    for (let k = 0; k < steps; k += 1) {
      const a = ((j + k / steps) * Math.PI) / 2;
      const b = ((j + (k + 1) / steps) * Math.PI) / 2;
      out.set(
        [
          0,
          0,
          0,
          radius_m * Math.cos(a),
          radius_m * Math.sin(a),
          0,
          radius_m * Math.cos(b),
          radius_m * Math.sin(b),
          0,
        ],
        k * 9,
      );
    }
    return out;
  };
  const join = (a: Float32Array, b: Float32Array) => {
    const out = new Float32Array(a.length + b.length);
    out.set(a);
    out.set(b, a.length);
    return out;
  };
  return {
    dark: join(quarter(0), quarter(2)),
    light: join(quarter(1), quarter(3)),
  };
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

/** True when the centre of gravity of the body is more than 1 mm from the total: then the
 *  hollow disc of the body is drawn. */
export function bodyApart(mass: SceneMass): boolean {
  const body = mass.body.cg_m;
  const total = mass.total.cg_m;
  if (!finiteVector(body) || !finiteVector(total)) return false;
  return new Vector3(...body).distanceTo(new Vector3(...total)) > APART_M;
}

/** The size of the craft for the marks, metres: the largest side of the box of the lofts of
 *  the drawn parts and of the places of the marks. The parts come after the scene: until then
 *  the places give the size. */
export function craftSize(
  parts: ReadonlyMap<string, Pick<PartObjects, "loft">>,
  scene: SceneMessage | null,
): number {
  const box = new Box3();
  for (const { loft } of parts.values()) {
    if (loft.geometry.boundingBox === null) loft.geometry.computeBoundingBox();
    box.union(loft.geometry.boundingBox!); // the lofts are in body axes
  }
  const add = (v: readonly unknown[]) => {
    if (finiteVector(v)) box.expandByPoint(new Vector3(...(v as number[])));
  };
  if (scene !== null) {
    add(scene.mass.total.cg_m);
    for (const m of scene.point_masses) add(m.position_m);
    for (const r of scene.radars) add(r.position_m);
    for (const p of scene.propellers) add(p.centre_m);
  }
  if (box.isEmpty()) return LEAST_SIZE_M;
  const side = box.getSize(new Vector3());
  return Math.max(LEAST_SIZE_M, side.x, side.y, side.z);
}

/** The box of a circle of `radius` about the unit `normal` through `centre`. */
function circleBox(centre: Vec3, normal: Vec3, radius: number): Box3 {
  const n = new Vector3(...normal).normalize();
  const half = new Vector3(
    radius * Math.sqrt(Math.max(0, 1 - n.x * n.x)),
    radius * Math.sqrt(Math.max(0, 1 - n.y * n.y)),
    radius * Math.sqrt(Math.max(0, 1 - n.z * n.z)),
  );
  const c = new Vector3(...centre);
  return new Box3(c.clone().sub(half), c.clone().add(half));
}

/** The box of a sphere of `radius` about `centre`. */
function ballBox(centre: Vec3, radius: number): Box3 {
  return new Sphere(new Vector3(...centre), radius).getBoundingBox(new Box3());
}

/** The distance along `ray` (in the frame of the shape) to `shape`, or null. `width`: the half
 *  width of a ring, metres. */
function shapeDistance(
  ray: Ray,
  shape: PickShape,
  width: number,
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
    return ray.at(t, point).distanceTo(centre) <= shape.radius ? t : null;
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
      : Math.abs(r - shape.radius) <= width;
  return inside ? ray.origin.distanceTo(point) : null;
}

/** The distance along `ray` (view axes) to the nearest shape of `pick`, or null. `pixel_m`:
 *  the size of one CSS pixel at a point in view axes; a ring takes RING_PICK_PX of them on each
 *  side of its line. The frame of the mark has no scale, so a distance in its frame is the same
 *  in view axes. The world matrices must be current. */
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
    const width =
      shape.kind === "ring"
        ? RING_PICK_PX *
          pixel_m(pick.frame.localToWorld(new Vector3(...shape.centre)))
        : 0;
    const t = shapeDistance(local, shape, width);
    if (t !== null && (best === null || t < best)) best = t;
  }
  return best;
}

/** A material of a mark: drawn over the lofts and the ghost (no depth test, drawn last). */
function markMaterial(
  colour: ColorRepresentation,
  opacity = 1,
): MeshBasicNodeMaterial {
  return new MeshBasicNodeMaterial({
    color: new Color(colour),
    side: DoubleSide,
    depthTest: false,
    depthWrite: false,
    transparent: true, // in the transparent list: after the ghost, as the lines of marks.ts
    opacity,
  });
}

/** A geometry of the triangles `positions` (nine numbers for each). */
function triangles(positions: Float32Array): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.computeBoundingSphere();
  return geometry;
}

type Item = { group: Group; frame: Object3D; shapes: PickShape[]; box: Box3 };

export class MassMarks {
  /** The marks, in body axes. The page adds the group to the root of the stage. */
  readonly group = new Group();
  private readonly frameGroups = new Map<string, Group>();
  private readonly items = new Map<string, Item>();
  private readonly facing: Object3D[] = [];
  private readonly geometries: BufferGeometry[] = [];
  private readonly batches: LineBatch[] = [];
  private readonly ink: MeshBasicNodeMaterial;
  private readonly paper: MeshBasicNodeMaterial;
  private readonly disc: MeshBasicNodeMaterial;
  private readonly inkColour: ColorRepresentation;
  private scene: SceneMessage | null = null;
  private size = 0;
  private bodyDisc: Mesh | null = null;

  /** `ink`: the colour of the marks; the light quarters of the disc are white. */
  constructor(ink: ColorRepresentation = "#10151c") {
    this.group.name = "mass marks";
    this.inkColour = ink;
    this.ink = markMaterial(ink);
    this.paper = markMaterial("#ffffff");
    this.disc = markMaterial(ink, 0.35);
  }

  /** The group of the marks of each thing, by its key (the body: `BODY`). */
  get objects(): ReadonlyMap<string, Group> {
    return new Map([...this.items].map(([key, item]) => [key, item.group]));
  }

  /** The hollow disc of the body, or null when the body is at the total. */
  get hollow(): Mesh | null {
    return this.bodyDisc;
  }

  /** The pick of the marks of each thing, by its key. */
  get picks(): ReadonlyMap<string, MarkPick> {
    return new Map(
      [...this.items].map(([key, { frame, shapes }]) => [
        key,
        { frame, shapes },
      ]),
    );
  }

  /** The box in view axes of the marks of `key`, or null when it has none. The world matrices
   *  must be current. */
  boxOf(key: string): Box3 | null {
    const item = this.items.get(key);
    if (item === undefined) return null;
    return item.box.clone().applyMatrix4(item.frame.matrixWorld);
  }

  /** Make the marks of `scene` (null: none) for a craft of `size_m`. True when they changed. */
  sync(scene: SceneMessage | null, size_m: number): boolean {
    if (scene === this.scene && size_m === this.size) return false;
    this.clear();
    this.scene = scene;
    this.size = size_m;
    if (scene === null) return true;
    const marks = marksOf(scene);
    const root = scene.frames.find((f) => f.parent === null)?.name ?? null;
    if (marks.has(BODY)) this.bodyMarks(scene.mass, root, size_m);
    const total = scene.mass.total.mass_kg;
    for (const m of scene.point_masses) {
      if (!marks.has(m.name)) continue;
      const r = ballRadius(m.mass_kg, total, size_m);
      const ball = this.mesh(new SphereGeometry(r, 16, 12), this.ink);
      ball.position.set(...m.position_m);
      ball.renderOrder = MARK_ORDER + 1; // over the discs of the centre of gravity
      this.item(
        m.name,
        m.frame,
        [ball],
        [{ kind: "ball", centre: m.position_m, radius: r }],
        ballBox(m.position_m, r),
      );
    }
    for (const radar of scene.radars) {
      if (!marks.has(radar.name)) continue;
      const r = PUCK_SIZE * size_m;
      const puck = this.mesh(new CylinderGeometry(r, r, r * 0.6, 24), this.ink);
      puck.position.set(...radar.position_m);
      puck.quaternion.copy(
        new Quaternion().setFromUnitVectors(
          new Vector3(0, 1, 0),
          new Vector3(...radar.boresight).normalize(),
        ),
      );
      const beam = this.lines(beamSegment(radar, BEAM_SIZE * size_m));
      const box = ballBox(radar.position_m, r).union(
        new Box3().setFromArray(beamSegment(radar, BEAM_SIZE * size_m)),
      );
      this.item(
        radar.name,
        radar.frame,
        [puck, beam.lines],
        [{ kind: "ball", centre: radar.position_m, radius: r }],
        box,
      );
    }
    for (const propeller of scene.propellers) {
      if (!marks.has(propeller.name)) continue;
      const disc = this.mesh(
        triangles(propellerDisc(propeller, DISC_SEGMENTS)),
        this.disc,
      );
      const radius = propeller.diameter_m! / 2;
      this.item(
        propeller.name,
        propeller.frame,
        [disc],
        [
          {
            kind: "disc",
            centre: propeller.centre_m,
            normal: propeller.axis,
            radius,
          },
        ],
        circleBox(propeller.centre_m, propeller.axis, radius),
      );
    }
    return true;
  }

  /** Turn the discs of the centre of gravity to `camera`, before each frame. */
  faceCamera(camera: Object3D): void {
    const view = camera.getWorldQuaternion(new Quaternion());
    for (const mesh of this.facing) {
      const parent = mesh.parent!.getWorldQuaternion(new Quaternion());
      mesh.quaternion.copy(parent.invert().multiply(view));
    }
  }

  dispose(): void {
    this.clear();
    this.scene = null;
    this.ink.dispose();
    this.paper.dispose();
    this.disc.dispose();
  }

  /** The disc of the total, the hollow disc of the body and the three rings of gyration. */
  private bodyMarks(mass: SceneMass, root: string | null, size_m: number) {
    const { cg_m, axes, gyration_m } = mass.total;
    const radius = DISC_SIZE * size_m;
    const objects: Object3D[] = [];
    const shapes: PickShape[] = [];
    const box = ballBox(cg_m, radius);
    const { dark, light } = discQuarters(radius, DISC_SEGMENTS);
    const disc = new Group();
    disc.add(this.mesh(triangles(dark), this.ink));
    disc.add(this.mesh(triangles(light), this.paper));
    objects.push(this.facingAt(disc, cg_m));
    shapes.push({ kind: "facing", centre: cg_m, radius });
    if (bodyApart(mass)) {
      const outer = BODY_DISC * radius;
      const hollow = this.mesh(
        triangles(hollowDisc(outer * 0.6, outer, DISC_SEGMENTS)),
        this.ink,
      );
      objects.push(this.facingAt(hollow, mass.body.cg_m));
      shapes.push({ kind: "facing", centre: mass.body.cg_m, radius: outer });
      box.union(ballBox(mass.body.cg_m, outer));
      this.bodyDisc = hollow;
    }
    for (let k = 0; k < 3; k += 1) {
      const axis = axes?.[k]; // a row or a number that is not finite: no ring
      const k_m = gyration_m?.[k];
      if (!direction(axis) || !finite(k_m) || k_m <= 0) continue;
      objects.push(
        this.lines(ringPoints(cg_m, axis, k_m, RING_SEGMENTS)).lines,
      );
      shapes.push({
        kind: "ring",
        centre: cg_m,
        normal: axis,
        radius: k_m,
      });
      box.union(circleBox(cg_m, axis, k_m));
    }
    this.item(BODY, root, objects, shapes, box);
  }

  /** `object` at `centre`, turned to the camera before each frame. */
  private facingAt(object: Object3D, centre: Vec3): Object3D {
    object.position.set(...centre);
    this.facing.push(object);
    return object;
  }

  private mesh(
    geometry: BufferGeometry,
    material: MeshBasicNodeMaterial,
  ): Mesh {
    this.geometries.push(geometry);
    const mesh = new Mesh(geometry, material);
    mesh.renderOrder = MARK_ORDER;
    return mesh;
  }

  private lines(segments: Float32Array): LineBatch {
    const batch = markLines("axis", this.inkColour);
    batch.set(segments);
    this.batches.push(batch);
    return batch;
  }

  /** The group of the frame `name` (made the first time); the group of all marks for null. */
  private frameGroup(name: string | null): Group {
    if (name === null) return this.group;
    let group = this.frameGroups.get(name);
    if (group === undefined) {
      group = new Group();
      group.name = `frame:${name}`;
      this.group.add(group);
      this.frameGroups.set(name, group);
    }
    return group;
  }

  private item(
    key: string,
    frame: string | null,
    objects: Object3D[],
    shapes: PickShape[],
    box: Box3,
  ): void {
    const group = new Group();
    group.name = `mark:${key}`;
    group.add(...objects);
    const parent = this.frameGroup(frame);
    parent.add(group);
    this.items.set(key, { group, frame: parent, shapes, box });
  }

  private clear(): void {
    for (const batch of this.batches) batch.dispose();
    for (const geometry of this.geometries) geometry.dispose();
    for (const group of this.frameGroups.values()) group.removeFromParent();
    for (const { group } of this.items.values()) group.removeFromParent();
    this.batches.length = 0;
    this.geometries.length = 0;
    this.facing.length = 0;
    this.frameGroups.clear();
    this.items.clear();
    this.bodyDisc = null;
  }
}
