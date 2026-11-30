// The marks of the mass, of the radars and of the propellers (page redesign 13.2), from the
// `scene` message, in body axes at zero joint angles:
//   - the total centre of gravity: a disc in four quarters, two dark and two light, that turns
//     to the camera, with one size on the screen at each zoom (as the pivot of a frame);
//   - the body alone: a smaller hollow disc, only when it is more than 1 mm from the total. It
//     is drawn under the disc of the total: a zoom parts the two;
//   - the inertia: three rings through the total centre of gravity, one about each principal
//     axis, each with the radius of gyration about that axis (a hoop of that radius with all the
//     mass has the same inertia about that axis: norton1999 section 10.7). Each ring is a thin
//     line with the colour and the dash of its sign (gyration.ts);
//   - a point mass: a ball whose volume is in proportion to its mass, drawn with the lights of
//     the view;
//   - a radar: a small puck of one size on the screen, and a thin line along its beam direction;
//   - a propeller: the rim of a disc of its diameter, a light disc inside it and a short line
//     on its axis.
// The page computes no mass number: each place, radius and axis is a number of the message. The
// size of a ball and of the beam line is a fraction of the size of the craft. An item with a
// number that is not finite (null in the message) has no mark. The two discs and the three
// rings have the thing of the body (`BODY`).
//
// Each mark is in the group of its frame (the frame of the item; the marks of the totals are in
// the root frame), so that it moves with its frame. At zero joint angles each frame group has
// no transform: the numbers are in body axes. The marks are drawn over the lofts and the ghost
// (no depth test, drawn last), as the marks of the frames (marks.ts), in the order of `ORDER`.
// Each line and each solid mark is on a light casing, which parts it from a part of the same
// tone. Before each frame the discs turn to the camera (`faceCamera`) and the marks of a fixed
// size get their scale (`scaleToScreen`).
//
// A chosen mark (`choose`: its thing is selected, show.ts) has the selection colour: a solid
// mark on its light casing, a line as the outline of a selected part (3 px on a casing of 5 px).
// The rings keep their colours: the colour and the dash say which axis a ring is.
//
// The pick (pick.ts) uses simple shapes in the frame of each mark, the same as what is drawn:
// a sphere for a ball, a disc at right angles to the ray for a disc of the centre of gravity
// and for a puck (their radius is in pixels), a flat disc for a propeller, and a flat ring for
// a ring of gyration, RING_PICK_PX pixels on each side of its line (a gap of a dash is picked
// too). The beam line of a radar and the axis line of a propeller are not picked. A ball at the
// total centre of gravity is nearer on the ray than the disc of the total: it is picked, and it
// is drawn after the discs.
import {
  Box3,
  BufferAttribute,
  BufferGeometry,
  CircleGeometry,
  Color,
  CylinderGeometry,
  DoubleSide,
  FrontSide,
  Group,
  Mesh,
  MeshBasicNodeMaterial,
  MeshStandardNodeMaterial,
  Plane,
  Quaternion,
  Ray,
  Sphere,
  SphereGeometry,
  Vector3,
  type ColorRepresentation,
  type Material,
  type Object3D,
} from "three/webgpu";
import {
  BODY,
  type Propeller,
  type SceneMass,
  type SceneMessage,
  type SceneRadar,
} from "#lib/link/protocol.ts";
import {
  metresPerPixel,
  type Size,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { RING_SIGNS, type Dash } from "./gyration.ts";
import { LINE_STYLES, type LineBatch, type LineStyleName } from "./lines.ts";
import { MARK_ORDER, markLines } from "./marks.ts";
import type { PartObjects } from "./parts.ts";

/** The constant `c` of the radius of a ball: `size_m * clamp(c * cbrt(mass / total), ...)`. */
export const BALL_SCALE = 0.1;
/** The least and the largest radius of a ball, as fractions of the size of the craft: a ball
 *  of 1 g can be seen and picked (a radius of 3 px or more when the craft is fitted in a
 *  window of 1280 x 800), and a ball heavier than the body is not larger than the craft. */
export const BALL_LEAST = 0.007;
export const BALL_MOST = 0.08;
/** The radius on the screen of the disc of the total centre of gravity, CSS pixels: the ink
 *  disc. Its light quarters are smaller by the rim. */
export const CG_DISC_PX = 10;
const CG_RIM_PX = 1.5;
/** The outer radius on the screen of the hollow disc of the body, CSS pixels, and the width of
 *  its line. */
export const BODY_DISC_PX = 6;
const BODY_LINE_PX = 2;
/** The radius on the screen of the puck of a radar, CSS pixels, and its height. */
export const PUCK_PX = 7;
const PUCK_HEIGHT_PX = 5;
/** The width of the light casing round a solid mark, CSS pixels. */
const HALO_PX = 1.5;
/** The length of the beam line of a radar, a fraction of the size of the craft. */
const BEAM_SIZE = 0.15;
/** The line on the axis of a propeller: this share of its diameter on each side of its
 *  centre. It is longer than the disc seen from the side. */
const AXIS_SHARE = 0.6;
/** The opacity of the light disc inside the rim of a propeller, and of a chosen one. */
const FILL_OPACITY = 0.12;
const FILL_CHOSEN_OPACITY = 0.2;
/** The body is "at the total" when its centre of gravity is nearer than this, metres. */
const APART_M = 0.001;
/** The least size of the craft for the marks, metres (a scene with no part and one point). */
const LEAST_SIZE_M = 0.1;
/** The half width of the pick of a ring of gyration, CSS pixels: a click at more than this
 *  from the line of the ring goes through it to the part behind. */
export const RING_PICK_PX = 4;
/** The largest angle of one segment of a ring, radians (a ring of 0.4 m at 600 px for each
 *  metre: a chord of 13 px, 0.2 px from its arc). */
const RING_STEP = (2 * Math.PI) / 120;
const DISC_SEGMENTS = 48;

/** The draw order of each layer of the marks, after the marks of the frames: the light discs
 *  of the propellers, the casings of the lines, the lines, the hollow disc of the body, the
 *  disc of the total, then the balls and the pucks. */
const ORDER = {
  fill: MARK_ORDER + 0.1,
  casing: MARK_ORDER + 0.2,
  line: MARK_ORDER + 0.3,
  hollow: MARK_ORDER + 0.4,
  total: MARK_ORDER + 0.5,
  solid: MARK_ORDER + 0.6,
};

/** The half width of the casing of a chosen line and of the edge of a ball, CSS pixels: the
 *  room that the line takes outside its place. */
const CASING_HALF_PX = LINE_STYLES.casing.width / 2;

/** The colours of the marks: the tokens of theme.css with the same comments. */
export type MarkColours = {
  /** `--mass-colour`: the disc of the centre of gravity and the hollow disc of the body. */
  mass: ColorRepresentation;
  /** `--mass-light`: the light quarters, and the casing under each mark. */
  light: ColorRepresentation;
  /** `--point-mass-colour`: the ball of a point mass. */
  pointMass: ColorRepresentation;
  /** `--gyration-1` to `--gyration-3`: the ring about each principal axis. */
  rings: readonly [
    ColorRepresentation,
    ColorRepresentation,
    ColorRepresentation,
  ];
  /** `--device-colour`: a radar and a propeller. */
  device: ColorRepresentation;
  /** `--selection-colour`: a chosen mark. */
  selection: ColorRepresentation;
};

/** The colours of the marks when the page gives none: the values of theme.css (theme.test.ts
 *  checks that they are the same). */
export const MARK_COLOURS: MarkColours = {
  mass: "#10151c",
  light: "#ffffff",
  pointMass: "#46515f",
  rings: ["#a34a00", "#00707d", "#8f2a9c"],
  device: "#2b3541",
  selection: "#1c58c7",
};

/** The kind of a mark: of the mass (the body, a point mass), of a radar, of a propeller. */
export type MarkKind = "mass" | "radar" | "propeller";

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
const FULL: Dash = { periods: 1, arcs: [[0, 1]] };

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

/** The ends of the segments `segments` (six numbers for each), as points. */
function endsOf(segments: Float32Array): Vec3[] {
  const points: Vec3[] = [];
  for (let k = 0; k < segments.length; k += 3)
    points.push([segments[k], segments[k + 1], segments[k + 2]]);
  return points;
}

/** The eight corners of the box of a sphere of `radius` about `centre`. */
function ballCorners([x, y, z]: Vec3, radius: number): Vec3[] {
  return [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [
    x + (k & 1 ? radius : -radius),
    y + (k & 2 ? radius : -radius),
    z + (k & 4 ? radius : -radius),
  ]);
}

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

/** A flat material of a mark: drawn over the lofts and the ghost (no depth test, drawn last). */
function flat(colour: ColorRepresentation, opacity = 1): MeshBasicNodeMaterial {
  return new MeshBasicNodeMaterial({
    color: new Color(colour),
    side: DoubleSide,
    depthTest: false,
    depthWrite: false,
    transparent: true, // in the transparent list: after the ghost, as the lines of marks.ts
    opacity,
  });
}

/** The material of a solid mark (a ball, a puck) that the lights of the view shade: it reads
 *  as a solid. Only its front faces are drawn: the solid is convex, so with no depth test its
 *  front faces do not hide each other. */
function lit(colour: ColorRepresentation): MeshStandardNodeMaterial {
  return new MeshStandardNodeMaterial({
    color: new Color(colour),
    roughness: 0.6,
    metalness: 0,
    side: FrontSide,
    depthTest: false,
    depthWrite: false,
    transparent: true,
  });
}

/** A geometry of the triangles `positions` (nine numbers for each). */
function triangles(positions: Float32Array): BufferGeometry {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.computeBoundingSphere();
  return geometry;
}

/** The room that a mark takes about its place on the screen: metres and CSS pixels (the two
 *  add). A label goes beside it (mass_labels.ts). */
export type Clear = { m: number; px: number };

/** A place in view axes and the room that a mark takes there. */
export type Anchor = { point: Vector3; clear: Clear };

/** A thin line of a mark and the light casing under it. */
type Cased = {
  line: LineBatch;
  casing: LineBatch;
  colour: ColorRepresentation;
};

type Item = {
  group: Group;
  frame: Object3D;
  shapes: PickShape[];
  /** The points that hold the mark, in its frame: a fit of the view holds them. A mark of a
   *  fixed size on the screen is its place only. */
  points: Vec3[];
  /** The place of the mark in its frame, and the room that it takes. */
  at: Vec3;
  clear: Clear;
  /** The other marks of the thing, each with its place and its room: a label of the mark
   *  does not lie on them. */
  others: { at: Vec3; clear: Clear }[];
  /** Give the mark the look of a chosen mark (true) or its own look. */
  look: (chosen: boolean) => void;
  chosen: boolean;
};

export class MassMarks {
  /** The marks, in body axes. The page adds the group to the root of the stage. */
  readonly group = new Group();
  private readonly frameGroups = new Map<string, Group>();
  private readonly items = new Map<string, Item>();
  /** The objects that turn to the camera, and those of a fixed size on the screen (made for
   *  one unit for each CSS pixel). */
  private readonly facing: Object3D[] = [];
  private readonly fixed: Object3D[] = [];
  private readonly geometries: BufferGeometry[] = [];
  private readonly batches: LineBatch[] = [];
  private readonly materials: {
    ink: MeshBasicNodeMaterial;
    inkChosen: MeshBasicNodeMaterial;
    light: MeshBasicNodeMaterial;
    fill: MeshBasicNodeMaterial;
    fillChosen: MeshBasicNodeMaterial;
    ball: MeshStandardNodeMaterial;
    device: MeshStandardNodeMaterial;
    chosen: MeshStandardNodeMaterial;
  };
  private scene: SceneMessage | null = null;
  private size = 0;
  private totalDisc: Object3D | null = null;
  private bodyDisc: Object3D | null = null;

  /** `colours`: the colours of the marks (the tokens of theme.css). */
  constructor(private readonly colours: MarkColours = MARK_COLOURS) {
    this.group.name = "mass marks";
    this.materials = {
      ink: flat(colours.mass),
      inkChosen: flat(colours.selection),
      light: flat(colours.light),
      fill: flat(colours.device, FILL_OPACITY),
      fillChosen: flat(colours.selection, FILL_CHOSEN_OPACITY),
      ball: lit(colours.pointMass),
      device: lit(colours.device),
      chosen: lit(colours.selection),
    };
  }

  /** The group of the marks of each thing, by its key (the body: `BODY`). */
  get objects(): ReadonlyMap<string, Group> {
    return new Map([...this.items].map(([key, item]) => [key, item.group]));
  }

  /** True when a mark is shown now. */
  get anyShown(): boolean {
    for (const { group } of this.items.values()) if (group.visible) return true;
    return false;
  }

  /** The disc of the total centre of gravity, or null with no total. */
  get total(): Object3D | null {
    return this.totalDisc;
  }

  /** The hollow disc of the body, or null when the body is at the total. */
  get hollow(): Object3D | null {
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

  /** The points in view axes that hold the marks of `key` (a ring by the points of its line,
   *  a ball by the corners of its box, a mark of a fixed size on the screen by its place), or
   *  null when it has none. The world matrices must be current. */
  pointsOf(key: string): Vec3[] | null {
    const item = this.items.get(key);
    if (item === undefined) return null;
    const point = new Vector3();
    return item.points.map((p) => {
      item.frame.localToWorld(point.set(...p));
      return [point.x, point.y, point.z];
    });
  }

  /** The place in view axes of the mark of `key` and the room that it takes there (for a
   *  label beside it), and the same for the other marks of its thing (the label does not lie
   *  on them); null when the thing has no mark. */
  anchorOf(key: string): (Anchor & { others: Anchor[] }) | null {
    const item = this.items.get(key);
    if (item === undefined) return null;
    item.frame.updateWorldMatrix(true, false);
    const anchor = ({ at, clear }: { at: Vec3; clear: Clear }): Anchor => ({
      point: item.frame.localToWorld(new Vector3(...at)),
      clear,
    });
    return { ...anchor(item), others: item.others.map(anchor) };
  }

  /** Make the marks of `scene` (null: none) for a craft of `size_m`. True when they changed.
   *  New marks are not chosen. */
  sync(scene: SceneMessage | null, size_m: number): boolean {
    if (scene === this.scene && size_m === this.size) return false;
    this.clear();
    this.scene = scene;
    this.size = size_m;
    if (scene === null) return true;
    const marks = marksOf(scene);
    const root = scene.frames.find((f) => f.parent === null)?.name ?? null;
    if (marks.has(BODY)) this.bodyMarks(scene.mass, root);
    const total = scene.mass.total.mass_kg;
    for (const m of scene.point_masses) {
      if (!marks.has(m.name)) continue;
      const radius = ballRadius(m.mass_kg, total, size_m);
      this.ballMark(m.name, m.frame, m.position_m, radius);
    }
    for (const radar of scene.radars)
      if (marks.has(radar.name)) this.radarMark(radar, BEAM_SIZE * size_m);
    for (const propeller of scene.propellers)
      if (marks.has(propeller.name)) this.propellerMark(propeller);
    return true;
  }

  /** Give the mark of `key` the look of a chosen mark (its thing is selected) or its own
   *  look. True when the look changed. */
  choose(key: string, chosen: boolean): boolean {
    const item = this.items.get(key);
    if (item === undefined || item.chosen === chosen) return false;
    item.chosen = chosen;
    item.look(chosen);
    return true;
  }

  /** Turn the discs of the centre of gravity and the edge of each ball to `camera`, before
   *  each frame. */
  faceCamera(camera: Object3D): void {
    const view = camera.getWorldQuaternion(new Quaternion());
    for (const object of this.facing) {
      const parent = object.parent!.getWorldQuaternion(new Quaternion());
      object.quaternion.copy(parent.invert().multiply(view));
    }
  }

  /** Give each mark of a fixed size its scale, before each frame: one unit of its geometry
   *  is one CSS pixel in `view` on a window of `window` CSS pixels (both cameras). */
  scaleToScreen(view: ViewState, window: Size): void {
    for (const object of this.fixed) {
      const parent = object.parent!;
      parent.updateWorldMatrix(true, false);
      const at = parent.localToWorld(object.position.clone()); // view axes
      const metres = metresPerPixel([at.x, at.y, at.z], view, window);
      object.scale.setScalar(Math.max(metres, 1e-9));
    }
  }

  dispose(): void {
    this.clear();
    this.scene = null;
    for (const material of Object.values(this.materials)) material.dispose();
  }

  /** The disc of the total, the hollow disc of the body and the three rings of gyration. */
  private bodyMarks(mass: SceneMass, root: string | null) {
    const { cg_m, axes, gyration_m } = mass.total;
    const { ink, inkChosen, light } = this.materials;
    const objects: Object3D[] = [];
    const shapes: PickShape[] = [];
    const points: Vec3[] = [cg_m];
    // the disc of the total: a light casing, the ink disc, the two light quarters over it
    const total = new Group();
    total.name = "total";
    const disc = this.mesh(
      new CircleGeometry(CG_DISC_PX, DISC_SEGMENTS),
      ink,
      ORDER.total + 0.01,
      "total:ink",
    );
    total.add(
      this.mesh(
        new CircleGeometry(CG_DISC_PX + HALO_PX, DISC_SEGMENTS),
        light,
        ORDER.total,
        "total:casing",
      ),
      disc,
      this.mesh(
        triangles(lightQuarters(CG_DISC_PX - CG_RIM_PX, DISC_SEGMENTS)),
        light,
        ORDER.total + 0.02,
        "total:light",
      ),
    );
    objects.push(this.onScreen(total, cg_m));
    shapes.push({ kind: "facing", centre: cg_m, radius_px: CG_DISC_PX });
    this.totalDisc = total;
    const inks = [disc];
    const others: Item["others"] = [];
    if (bodyApart(mass)) {
      // the hollow disc of the body, under the disc of the total
      const hollow = new Group();
      hollow.name = "hollow";
      const inner = BODY_DISC_PX - BODY_LINE_PX;
      const line = this.mesh(
        triangles(hollowDisc(inner, BODY_DISC_PX, DISC_SEGMENTS)),
        ink,
        ORDER.hollow + 0.01,
        "hollow:ink",
      );
      hollow.add(
        this.mesh(
          triangles(
            hollowDisc(inner - HALO_PX, BODY_DISC_PX + HALO_PX, DISC_SEGMENTS),
          ),
          light,
          ORDER.hollow,
          "hollow:casing",
        ),
        line,
      );
      objects.push(this.onScreen(hollow, mass.body.cg_m));
      shapes.push({
        kind: "facing",
        centre: mass.body.cg_m,
        radius_px: BODY_DISC_PX,
      });
      points.push(mass.body.cg_m);
      others.push({
        at: mass.body.cg_m,
        clear: { m: 0, px: BODY_DISC_PX + HALO_PX },
      });
      this.bodyDisc = hollow;
      inks.push(line);
    }
    for (let k = 0; k < 3; k += 1) {
      const axis = axes?.[k]; // a row or a number that is not finite: no ring
      const k_m = gyration_m?.[k];
      if (!direction(axis) || !finite(k_m) || k_m <= 0) continue;
      const segments = ringPoints(cg_m, axis, k_m, RING_SIGNS[k].dash);
      const ring = this.cased(segments, this.colours.rings[k], `ring:${k + 1}`);
      objects.push(ring.casing.lines, ring.line.lines);
      shapes.push({ kind: "ring", centre: cg_m, normal: axis, radius: k_m });
      points.push(...endsOf(segments));
    }
    this.item(BODY, root, objects, shapes, points, {
      at: cg_m,
      clear: { m: 0, px: CG_DISC_PX + HALO_PX },
      others,
      look: (chosen) => {
        for (const mesh of inks) mesh.material = chosen ? inkChosen : ink;
      },
    });
  }

  /** The ball of a point mass: a shaded sphere, and a light edge round it that turns to the
   *  camera. */
  private ballMark(key: string, frame: string, centre: Vec3, radius: number) {
    const { ball: own, chosen: accent } = this.materials;
    const ball = this.mesh(
      new SphereGeometry(radius, 32, 16),
      own,
      ORDER.solid + 0.01,
      "ball",
    );
    ball.position.set(...centre);
    const edge = this.lines(
      "casing",
      this.colours.light,
      ringPoints([0, 0, 0], [0, 0, 1], radius, FULL),
      ORDER.solid,
      "ball:casing",
    );
    const facing = new Group();
    facing.add(edge.lines);
    facing.position.set(...centre);
    this.facing.push(facing);
    this.item(
      key,
      frame,
      [facing, ball],
      [{ kind: "ball", centre, radius }],
      ballCorners(centre, radius),
      {
        at: centre,
        clear: { m: radius, px: CASING_HALF_PX },
        look: (chosen) => {
          ball.material = chosen ? accent : own;
        },
      },
    );
  }

  /** The puck of a radar (its axis along the beam direction, one size on the screen) and the
   *  line of its beam. */
  private radarMark(radar: SceneRadar, beam_m: number) {
    const { device, chosen: accent, light } = this.materials;
    const puck = new Group();
    puck.name = "puck";
    puck.position.set(...radar.position_m);
    puck.quaternion.setFromUnitVectors(
      new Vector3(0, 1, 0),
      new Vector3(...radar.boresight).normalize(),
    );
    const body = this.mesh(
      new CylinderGeometry(PUCK_PX, PUCK_PX, PUCK_HEIGHT_PX, 32),
      device,
      ORDER.solid + 0.01,
      "puck:body",
    );
    const around = PUCK_PX + HALO_PX;
    puck.add(
      this.mesh(
        new CylinderGeometry(around, around, PUCK_HEIGHT_PX + 2 * HALO_PX, 32),
        light,
        ORDER.solid,
        "puck:casing",
      ),
      body,
    );
    this.fixed.push(puck);
    const segment = beamSegment(radar, beam_m);
    const beam = this.cased(segment, this.colours.device, "beam");
    this.item(
      radar.name,
      radar.frame,
      [beam.casing.lines, beam.line.lines, puck],
      [{ kind: "facing", centre: radar.position_m, radius_px: PUCK_PX }],
      endsOf(segment),
      {
        at: radar.position_m,
        clear: { m: 0, px: PUCK_PX + HALO_PX },
        look: (chosen) => {
          body.material = chosen ? accent : device;
          this.restyle(beam, chosen);
        },
      },
    );
  }

  /** The rim of the disc of a propeller, a light disc inside it and the line on its axis. */
  private propellerMark(propeller: Propeller) {
    const { fill, fillChosen } = this.materials;
    const radius = propeller.diameter_m! / 2;
    const { centre_m, axis } = propeller;
    const disc = this.mesh(
      triangles(propellerDisc(propeller, DISC_SEGMENTS)),
      fill,
      ORDER.fill,
      "disc",
    );
    const rim = ringPoints(centre_m, axis, radius, FULL);
    const line = propellerAxis(propeller);
    const segments = new Float32Array(rim.length + line.length);
    segments.set(rim);
    segments.set(line, rim.length);
    const lines = this.cased(segments, this.colours.device, "rim");
    this.item(
      propeller.name,
      propeller.frame,
      [disc, lines.casing.lines, lines.line.lines],
      [{ kind: "disc", centre: centre_m, normal: axis, radius }],
      endsOf(segments),
      {
        at: centre_m,
        clear: { m: radius, px: CASING_HALF_PX },
        look: (chosen) => {
          disc.material = chosen ? fillChosen : fill;
          this.restyle(lines, chosen);
        },
      },
    );
  }

  /** `object` at `centre`, turned to the camera and scaled to the screen before each frame. */
  private onScreen(object: Object3D, centre: Vec3): Object3D {
    object.position.set(...centre);
    this.facing.push(object);
    this.fixed.push(object);
    return object;
  }

  private mesh<M extends Material>(
    geometry: BufferGeometry,
    material: M,
    order: number,
    name: string,
  ): Mesh<BufferGeometry, Material> {
    this.geometries.push(geometry);
    const mesh = new Mesh<BufferGeometry, Material>(geometry, material);
    mesh.renderOrder = order;
    mesh.name = name;
    return mesh;
  }

  private lines(
    style: LineStyleName,
    colour: ColorRepresentation,
    segments: Float32Array,
    order: number,
    name: string,
  ): LineBatch {
    const batch = markLines(style, colour, order);
    batch.set(segments);
    batch.lines.name = name;
    this.batches.push(batch);
    return batch;
  }

  /** The thin line `name` of `segments` in `colour`, on its light casing `name:casing`. */
  private cased(
    segments: Float32Array,
    colour: ColorRepresentation,
    name: string,
  ): Cased {
    return {
      casing: this.lines(
        "mark_casing",
        this.colours.light,
        segments,
        ORDER.casing,
        `${name}:casing`,
      ),
      line: this.lines("mark", colour, segments, ORDER.line, name),
      colour,
    };
  }

  /** A chosen line is the outline of a selected part: the selection colour, 3 px, on a
   *  casing of 5 px. Else it is the thin line of the mark in its own colour. */
  private restyle({ line, casing, colour }: Cased, chosen: boolean): void {
    const { light, selection } = this.colours;
    line.restyle(chosen ? "selection" : "mark", chosen ? selection : colour);
    casing.restyle(chosen ? "casing" : "mark_casing", light);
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
    points: Vec3[],
    rest: Pick<Item, "at" | "clear" | "look"> & Partial<Pick<Item, "others">>,
  ): void {
    const group = new Group();
    group.name = `mark:${key}`;
    group.add(...objects);
    const parent = this.frameGroup(frame);
    parent.add(group);
    this.items.set(key, {
      group,
      frame: parent,
      shapes,
      points,
      chosen: false,
      others: [],
      ...rest,
    });
  }

  private clear(): void {
    for (const batch of this.batches) batch.dispose();
    for (const geometry of this.geometries) geometry.dispose();
    for (const group of this.frameGroups.values()) group.removeFromParent();
    for (const { group } of this.items.values()) group.removeFromParent();
    this.batches.length = 0;
    this.geometries.length = 0;
    this.facing.length = 0;
    this.fixed.length = 0;
    this.frameGroups.clear();
    this.items.clear();
    this.totalDisc = null;
    this.bodyDisc = null;
  }
}
