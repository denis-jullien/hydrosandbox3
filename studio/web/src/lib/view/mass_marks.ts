// The drawn marks of the mass, of the radars and of the propellers (page redesign 13.2): which
// items of the `scene` message have a mark, and the class `MassMarks` that makes and keeps
// their objects in the view. The numbers of each shape are in mark_shapes.ts; the pick of the
// shapes is in mark_pick.ts. The marks, in body axes at zero joint angles:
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
// Each mark is in the group of its frame (the frame of the item; the marks of the totals are in the
// root frame), so that it moves with its frame. At zero joint angles each frame group has no
// transform: the numbers are in the axes of the scene. A live pose sets the matrix of each frame
// group (`pose`, called by live_pose.ts). The marks of the totals stay at zero joint angles: the
// page computes no mass number, and `live_pose` carries no totals of the posed craft (design
// 12.4; design 18.4 item 1). The marks are drawn over the lofts and the
// ghost (no depth test, drawn last), as the marks of the frames (marks.ts), in the order of
// `ORDER`. Each line and each solid mark is on a light casing, which parts it from a part of the
// same tone. Before each frame the discs turn to the camera (`faceCamera`) and the marks of a fixed
// size get their scale (`scaleToScreen`).
//
// A chosen mark (`choose`: its thing is selected, show.ts) has the selection colour: a solid
// mark on its light casing, a line as the outline of a selected part (3 px on a casing of 5 px).
// The rings keep their colours: the colour and the dash say which axis a ring is.
//
// The shapes of the pick (mark_pick.ts) are the same as what is drawn. A ball at the total
// centre of gravity is picked before the disc of the total, so it is drawn after the discs.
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
  Quaternion,
  SphereGeometry,
  Vector3,
  type ColorRepresentation,
  type Material,
  type Matrix4,
  type Object3D,
} from "three/webgpu";
import {
  BODY,
  type Propeller,
  type SceneMass,
  type SceneMessage,
  type SceneRadar,
} from "#lib/link/protocol.ts";
import type { PartData } from "#lib/link/session.svelte.ts";
import {
  metresPerPixel,
  type Size,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { RING_SIGNS } from "./gyration.ts";
import { LINE_STYLES, type LineBatch, type LineStyleName } from "./lines.ts";
import type { MarkPick, PickShape } from "./mark_pick.ts";
import {
  ballCorners,
  ballRadius,
  beamSegment,
  endsOf,
  FULL,
  hollowDisc,
  lightQuarters,
  propellerAxis,
  propellerDisc,
  ringPoints,
} from "./mark_shapes.ts";
import { MARK_ORDER, markLines } from "./marks.ts";
import { placeAt } from "./live_pose.ts";
import type { PartObjects } from "./parts.ts";
import { craftScene, rootFrame, type CraftScene } from "./sets.ts";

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
/** The opacity of the light disc inside the rim of a propeller, and of a chosen one. */
const FILL_OPACITY = 0.12;
const FILL_CHOSEN_OPACITY = 0.2;
/** The body is "at the total" when its centre of gravity is nearer than this, metres. */
const APART_M = 0.001;
/** The least size of the craft for the marks, metres (a scene with no part and one point). */
const LEAST_SIZE_M = 0.1;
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

const finite = (...values: unknown[]): boolean =>
  values.every((v) => typeof v === "number" && Number.isFinite(v));
const finiteVector = (v: readonly unknown[] | null | undefined): boolean =>
  Array.isArray(v) && v.length === 3 && finite(...v);
/** A vector that is finite and not zero (an axis, a direction). */
const direction = (v: readonly unknown[] | null | undefined): boolean =>
  finiteVector(v) && Math.hypot(...(v as number[])) > 0;

/** Each item of the scene that has a kind of mark, by its thing: the body, each point mass,
 *  each radar, each propeller (also one with a number that is not finite). */
export function itemsOf(scene: CraftScene | null): Map<string, MarkKind> {
  const items = new Map<string, MarkKind>();
  if (scene === null) return items;
  items.set(BODY, "mass");
  for (const m of scene.point_masses) items.set(m.name, "mass");
  for (const r of scene.radars) items.set(r.name, "radar");
  for (const p of scene.propellers) items.set(p.name, "propeller");
  return items;
}

/** The items of the scene that have a mark: those whose numbers are finite. A ball needs the
 *  scale of the balls, the total mass of the craft (sets.ts, `scale_kg`). */
export function marksOf(scene: CraftScene | null): Map<string, MarkKind> {
  const marks = new Map<string, MarkKind>();
  if (scene === null) return marks;
  const total = scene.mass.total;
  if (finite(total.mass_kg) && finiteVector(total.cg_m))
    marks.set(BODY, "mass");
  for (const m of scene.point_masses)
    if (
      finite(scene.scale_kg) &&
      finite(m.mass_kg) &&
      finiteVector(m.position_m)
    )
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

/** True when the centre of gravity of the body is more than 1 mm from the total: then the
 *  hollow disc of the body is drawn. */
export function bodyApart(mass: SceneMass): boolean {
  const body = mass.body.cg_m;
  const total = mass.total.cg_m;
  if (!finiteVector(body) || !finiteVector(total)) return false;
  return new Vector3(...body).distanceTo(new Vector3(...total)) > APART_M;
}

/** The boxes of the lofts of the drawn parts, in body axes. */
export function loftBoxes(
  parts: ReadonlyMap<string, Pick<PartObjects, "loft">>,
): Box3[] {
  return [...parts.values()].map(({ loft }) => {
    if (loft.geometry.boundingBox === null) loft.geometry.computeBoundingBox();
    return loft.geometry.boundingBox!.clone();
  });
}

/** The size of the whole craft for the marks, metres: the size (`sizeOf`) of the loft points of
 *  each part of `scene` whose arrays came (the digest of the scene), and of the marks of the
 *  scene. */
export function craftSize(
  scene: SceneMessage | null,
  parts: ReadonlyMap<string, PartData>,
): number {
  if (scene === null) return sizeOf([], null);
  const boxes = scene.parts.flatMap((part) => {
    const data = parts.get(part.name);
    if (data === undefined || data.digest !== part.digest) return [];
    return [new Box3().setFromArray(data.arrays.loft_points)];
  });
  return sizeOf(boxes, craftScene(scene));
}

/** The size of a drawing, metres: the largest side of the box of `boxes` (the lofts, in the
 *  axes of the scene) and of the places of the marks of `scene`. The parts come after the
 *  scene: until then the places give the size. */
export function sizeOf(
  boxes: Iterable<Box3>,
  scene: CraftScene | null,
): number {
  const box = new Box3();
  for (const each of boxes) box.union(each);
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
  /** The marks, in the axes of the scene. The page adds the group to the root of the stage. */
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
  private scene: CraftScene | null = null;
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
  sync(scene: CraftScene | null, size_m: number): boolean {
    if (scene === this.scene && size_m === this.size) return false;
    this.clear();
    this.scene = scene;
    this.size = size_m;
    if (scene === null) return true;
    const marks = marksOf(scene);
    if (marks.has(BODY)) this.bodyMarks(scene.mass, rootFrame(scene));
    const total = scene.scale_kg;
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

  /** Put the group of each frame in the place of its frame: `matrixOf(frame)` is the matrix of
   *  the frame (body axes), null for the identity. True when a group moved. */
  pose(matrixOf: (frame: string) => Matrix4 | null): boolean {
    let moved = false;
    for (const [frame, group] of this.frameGroups)
      moved = placeAt(group, matrixOf(frame)) || moved;
    return moved;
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
      group.matrixAutoUpdate = false; // the matrix is the pose of the frame (`pose`)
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
