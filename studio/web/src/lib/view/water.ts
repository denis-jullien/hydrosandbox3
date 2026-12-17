// The calm-water plane of a live pose (design 8.3 of the live desk): the plane n · x = offset_m
// in body axes, as `live_pose.water` gives it. The tap computes n and offset_m with the core
// (n = Rᵀ e_z, offset_m = -p_z): the page computes no sea and no attitude. The craft stays at
// its place in the view (body axes), so the water moves, not the craft.
//
// The drawing: a flat disc on the plane, about the point of the plane nearest to the centre of
// the craft, with a radius of WATER_SIZES sizes of the craft (the largest side of the box of the
// lofts at zero joint angles). One flat colour (`--water-colour`) at a low opacity
// (`--water-alpha`): the parts under the water show through it, a little tinted. The studio
// look is quiet.
//
// Depth and order: the water has the depth test and writes no depth. It is drawn after the
// opaque objects (a loft in front of the plane hides it; a part behind it is tinted) and after
// the grid lines (GRID_ORDER, -1), before the faint lofts (order 0). The grid lines write no
// depth either, so the two do not fight where the water lies on the plane z = 0 of the grid;
// the water is pushed back a little in depth (a polygon offset) as the grid lines are, so that
// an opaque line on the same plane (an axis line) stays over it.
//
// The water is in its own group at the root of the stage: not in the group of the craft, so it
// is not in the pick (pick.ts) and not in a fit (boxes.ts). With no pose, with the layer `water`
// off, or with no craft drawn, it is hidden.
import {
  Box3,
  CircleGeometry,
  Color,
  DoubleSide,
  Group,
  Mesh,
  MeshBasicNodeMaterial,
  Vector3,
  type ColorRepresentation,
} from "three/webgpu";
import type { Vec3 } from "./camera.ts";

/** The radius of the water, in sizes of the craft (no source: two sizes show the water round
 *  the whole craft in a fit of the craft, and do not fill the view). */
export const WATER_SIZES = 2;
/** The draw order of the water: after the grid lines (-1), before the faint lofts (0). */
export const WATER_ORDER = -0.5;
/** The count of the segments of the edge of the disc (no source: a round edge at each zoom). */
const SEGMENTS = 96;

/** The colours of the water when the page gives none: the values of theme.css (theme.test.ts
 *  checks that they are the same). */
export const WATER_COLOURS = { colour: "#0a5cc2", alpha: 0.12 };

/** The calm water of a pose (`live_pose.water`). */
export type Water = { normal: Vec3; offset_m: number };

/** The plane n · x = offset_m as its point nearest to `about` and its unit normal (body axes);
 *  null when the normal is zero or a number is not finite. */
export function waterPlane(
  normal: Vec3,
  offset_m: number,
  about: Vec3 = [0, 0, 0],
): { point: Vec3; unit: Vec3 } | null {
  const [nx, ny, nz] = normal;
  const length = Math.hypot(nx, ny, nz);
  if (!Number.isFinite(length) || length === 0 || !Number.isFinite(offset_m))
    return null;
  if (!about.every(Number.isFinite)) return null;
  const unit: Vec3 = [nx / length, ny / length, nz / length];
  // the signed distance of `about` from the plane, along the unit normal
  const off =
    unit[0] * about[0] +
    unit[1] * about[1] +
    unit[2] * about[2] -
    offset_m / length;
  return {
    point: [
      about[0] - off * unit[0],
      about[1] - off * unit[1],
      about[2] - off * unit[2],
    ],
    unit,
  };
}

const UP = new Vector3(0, 0, 1); // the normal of the disc of CircleGeometry
const unitNow = new Vector3();

export class WaterPlane {
  /** The water, in body axes. The page adds the group to the root of the stage. */
  readonly group = new Group();
  readonly mesh: Mesh<CircleGeometry, MeshBasicNodeMaterial>;
  /** The centre of the craft (body axes) and its size, metres; null: no craft drawn. */
  private craft: { centre: Vec3; size: number } | null = null;
  private water: Water | null = null;
  private on = false;

  constructor(
    colour: ColorRepresentation = WATER_COLOURS.colour,
    alpha: number = WATER_COLOURS.alpha,
  ) {
    this.group.name = "water";
    this.group.visible = false;
    const material = new MeshBasicNodeMaterial({
      color: new Color(colour),
      transparent: true,
      opacity: alpha,
      depthWrite: false,
      side: DoubleSide, // seen from above and from below
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 4,
    });
    this.mesh = new Mesh(new CircleGeometry(1, SEGMENTS), material);
    this.mesh.name = "water";
    this.mesh.renderOrder = WATER_ORDER;
    this.group.add(this.mesh);
  }

  /** The box of the craft at zero joint angles (body axes): the centre and the size of the
   *  water. An empty box: no craft, no water. True when the drawn water changed. */
  fit(box: Box3): boolean {
    let craft: { centre: Vec3; size: number } | null = null;
    if (!box.isEmpty()) {
      const centre = box.getCenter(new Vector3());
      const side = box.getSize(new Vector3());
      const size = Math.max(side.x, side.y, side.z);
      if (size > 0) craft = { centre: [centre.x, centre.y, centre.z], size };
    }
    const same =
      craft === this.craft ||
      (craft !== null &&
        this.craft !== null &&
        craft.size === this.craft.size &&
        craft.centre.every((v, k) => v === this.craft!.centre[k]));
    if (same) return false;
    this.craft = craft;
    return this.layout();
  }

  /** The water of the newest pose, or null (no pose). True when the drawn water changed. */
  place(water: Water | null): boolean {
    const now = this.water;
    if (
      water === now ||
      (water !== null &&
        now !== null &&
        water.offset_m === now.offset_m &&
        water.normal.every((v, k) => v === now.normal[k]))
    )
      return false;
    this.water = water;
    return this.layout();
  }

  /** The layer `water` (show.ts): on or off. True when the drawn water changed. */
  show(on: boolean): boolean {
    if (on === this.on) return false;
    this.on = on;
    return this.layout();
  }

  dispose(): void {
    this.group.removeFromParent();
    this.mesh.geometry.dispose();
    this.mesh.material.dispose();
  }

  /** Put the disc on the plane about the craft, or hide it. No new object for a pose: the
   *  place, the turn and the scale of the mesh are set in place. True when the water was drawn
   *  before or is drawn now (a hidden water that changes asks for no frame). */
  private layout(): boolean {
    const { craft, water } = this;
    const before = this.group.visible;
    const plane =
      craft === null || water === null
        ? null
        : waterPlane(water.normal, water.offset_m, craft.centre);
    this.group.visible = this.on && plane !== null;
    if (plane !== null && craft !== null) {
      this.mesh.position.set(...plane.point);
      this.mesh.quaternion.setFromUnitVectors(UP, unitNow.set(...plane.unit));
      this.mesh.scale.setScalar(WATER_SIZES * craft.size);
    }
    return before || this.group.visible;
  }
}
