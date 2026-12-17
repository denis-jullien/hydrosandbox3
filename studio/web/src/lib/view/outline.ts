// The outline of the selected parts (design 9.5): for each marked part, the outlines of its
// stations and its silhouette, in the selection colour, 3 px, on a white casing of 5 px (thus the
// line reads on the light view and the casing parts it from the colours of the parts).
//
// The silhouette is the set of the edges of the loft between a face that looks to the camera
// and a face that looks away, with each edge of only one face. It is made again on the CPU
// before each frame drawn with a new view, and drawn with the wide lines of lines.ts. Thus it
// works on both back ends of the renderer: no post-processing pass.
//
// A live pose: the lines of a part have the matrix of the group of its loft (the frame of the
// part, craft.ts), and its silhouette is made for the camera in the axes of the part at zero
// joint angles (`localCamera` of live_pose.ts), again for each new pose. Each part has its own
// lines: the parts of two frames move apart.
//
// Depth: the station outlines are hidden by the lofts in front of them (the far side of the
// part is not drawn); the silhouette is drawn over all (it shows where the selected part is,
// also behind another part). Both come after the ghost of the references, so the ghost does
// not wash them out, and before the marks of the frames.
import { Group, type ColorRepresentation } from "three/webgpu";
import type { Vec3, ViewState } from "./camera.ts";
import { LineBatch, type LineStyleName } from "./lines.ts";
import { localCamera, placeAt } from "./live_pose.ts";
import type { PartObjects } from "./parts.ts";

/** The draw order of the casing and of the line: after the ghost (3), before the marks (5). */
const CASING_ORDER = 4;
const LINE_ORDER = 4.5;
const NO_FACE = 0xffffffff;

/** The edges of a loft and the plane of each face, in body axes. */
export type EdgeTable = {
  /** The points of the loft, (n, 3). */
  points: Float32Array;
  /** For each face: its normal (not of unit length) and one of its points, six numbers. */
  faces: Float32Array;
  /** For each edge: its two points (indices of `points`) and its two faces (NO_FACE for an
   *  edge of one face), four numbers. */
  edges: Uint32Array;
};

/** The edge table of the triangles `triangles` (k, 3) of `points` (n, 3). Points at the same
 *  place are one point (a seam of the loft is not an edge of one face). */
export function edgeTable(
  points: Float32Array,
  triangles: Uint32Array,
): EdgeTable {
  const same = new Map<string, number>();
  const id = new Uint32Array(points.length / 3);
  for (let i = 0; i < id.length; i += 1) {
    const key = `${points[3 * i]},${points[3 * i + 1]},${points[3 * i + 2]}`;
    let k = same.get(key);
    if (k === undefined) same.set(key, (k = i));
    id[i] = k;
  }
  const count = triangles.length / 3;
  const faces = new Float32Array(count * 6);
  const found = new Map<number, number[]>(); // key a * n + b (a < b): points and faces
  const n = id.length;
  for (let f = 0; f < count; f += 1) {
    const v = [
      id[triangles[3 * f]],
      id[triangles[3 * f + 1]],
      id[triangles[3 * f + 2]],
    ];
    const [a, b, c] = v.map((k) => points.subarray(3 * k, 3 * k + 3));
    const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const w = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    faces.set(
      [
        u[1] * w[2] - u[2] * w[1],
        u[2] * w[0] - u[0] * w[2],
        u[0] * w[1] - u[1] * w[0],
      ],
      6 * f,
    );
    faces.set(a, 6 * f + 3);
    for (let e = 0; e < 3; e += 1) {
      const p = Math.min(v[e], v[(e + 1) % 3]);
      const q = Math.max(v[e], v[(e + 1) % 3]);
      if (p === q) continue; // a face of no area
      const entry = found.get(p * n + q);
      if (entry === undefined) found.set(p * n + q, [p, q, f, NO_FACE]);
      else if (entry[3] === NO_FACE) entry[3] = f; // a third face is not used
    }
  }
  const edges = new Uint32Array(found.size * 4);
  let at = 0;
  for (const entry of found.values()) {
    edges.set(entry, at);
    at += 4;
  }
  return { points, faces, edges };
}

/** The camera of `view` in the axes of the root of the stage (the body axes): its place and
 *  the direction in which it looks. A view point (x, y, z) is the point (x, -y, -z). */
export function bodyCamera(view: ViewState): {
  eye: Vec3;
  forward: Vec3;
  ortho: boolean;
} {
  const [px, py, pz] = view.position;
  const d = view.target.map((t, k) => t - view.position[k]);
  const length = Math.hypot(...d) || 1;
  return {
    eye: [px, -py, -pz],
    forward: [d[0] / length, -d[1] / length, -d[2] / length],
    ortho: view.ortho,
  };
}

/** The segments of the silhouette of `table` seen by `camera` (body axes): six numbers for
 *  each edge between a face that looks to the camera and one that looks away, and for each
 *  edge of one face. */
export function silhouetteSegments(
  table: EdgeTable,
  camera: { eye: Vec3; forward: Vec3; ortho: boolean },
): Float32Array {
  const { points, faces, edges } = table;
  const front = new Uint8Array(faces.length / 6);
  const [ex, ey, ez] = camera.eye;
  const [fx, fy, fz] = camera.forward;
  for (let f = 0; f < front.length; f += 1) {
    const o = 6 * f;
    const look = camera.ortho
      ? -(faces[o] * fx + faces[o + 1] * fy + faces[o + 2] * fz)
      : faces[o] * (ex - faces[o + 3]) +
        faces[o + 1] * (ey - faces[o + 4]) +
        faces[o + 2] * (ez - faces[o + 5]);
    front[f] = look > 0 ? 1 : 0;
  }
  const out = new Float32Array(edges.length * 1.5);
  let at = 0;
  for (let e = 0; e < edges.length; e += 4) {
    const fa = edges[e + 2];
    const fb = edges[e + 3];
    if (fb !== NO_FACE && front[fa] === front[fb]) continue;
    out.set(points.subarray(3 * edges[e], 3 * edges[e] + 3), at);
    out.set(points.subarray(3 * edges[e + 1], 3 * edges[e + 1] + 3), at + 3);
    at += 6;
  }
  return out.slice(0, at);
}

type Outlined = {
  objects: PartObjects;
  table: EdgeTable;
  /** The outlines of the stations (a casing, then a line), hidden by the lofts in front. */
  sections: LineBatch[];
  /** The silhouette (a casing, then a line), drawn over all. */
  silhouette: LineBatch[];
};

export class SelectionOutline {
  /** The lines, in body axes. The page adds the group to the group of the arrays
   *  (drawing.ts). */
  readonly group = new Group();
  private readonly outlined = new Map<string, Outlined>();
  private view: ViewState | null = null;

  constructor(
    private readonly colour: ColorRepresentation = "#1c58c7",
    private readonly casing: ColorRepresentation = "#ffffff",
  ) {
    this.group.name = "selection outline";
  }

  /** Outline the parts `names` of `drawn` (each with its loft shown). True when it changed. */
  set(
    names: ReadonlySet<string>,
    drawn: ReadonlyMap<string, PartObjects>,
  ): boolean {
    let changed = false;
    for (const [name, item] of this.outlined) {
      if (names.has(name) && drawn.get(name) === item.objects) continue;
      for (const batch of item.sections) batch.dispose();
      for (const batch of item.silhouette) batch.dispose();
      this.outlined.delete(name);
      changed = true;
    }
    for (const name of names) {
      const objects = drawn.get(name);
      if (objects === undefined || this.outlined.has(name)) continue;
      const geometry = objects.loft.geometry;
      const table = edgeTable(
        geometry.getAttribute("position").array as Float32Array,
        geometry.getIndex()!.array as Uint32Array,
      );
      const sections = this.pair(true);
      for (const batch of sections) batch.set(objects.sections);
      this.outlined.set(name, {
        objects,
        table,
        sections,
        silhouette: this.pair(false),
      });
      changed = true;
    }
    if (changed) {
      this.pose(); // the new lines in the place of their frame
      this.view = null; // the silhouettes are made at the next frame
    }
    return changed;
  }

  /** Put the lines of each outlined part in the place of its frame: the matrix of the group of
   *  its loft (craft.ts). The silhouettes are made again at the next frame. True when a line
   *  moved. */
  pose(): boolean {
    let moved = false;
    for (const { objects, sections, silhouette } of this.outlined.values()) {
      const matrix = objects.loft.parent?.matrix ?? null;
      for (const batch of sections)
        moved = placeAt(batch.lines, matrix) || moved;
      for (const batch of silhouette)
        moved = placeAt(batch.lines, matrix) || moved;
    }
    if (moved) this.view = null;
    return moved;
  }

  /** Before each frame: the silhouettes for `view`, when the view, the parts or the pose
   *  changed. */
  update(view: ViewState): void {
    if (view === this.view) return;
    this.view = view;
    const camera = bodyCamera(view);
    for (const item of this.outlined.values()) {
      const matrix = item.objects.loft.parent?.matrix;
      const seen = matrix ? localCamera(camera, matrix) : camera;
      const segments = silhouetteSegments(item.table, seen);
      for (const batch of item.silhouette) batch.set(segments);
    }
  }

  dispose(): void {
    for (const item of this.outlined.values()) {
      for (const batch of item.sections) batch.dispose();
      for (const batch of item.silhouette) batch.dispose();
    }
    this.outlined.clear();
  }

  /** A casing and a line on it, in the group. `depthTest`: hidden by the lofts in front. */
  private pair(depthTest: boolean): LineBatch[] {
    return (["casing", "selection"] as LineStyleName[]).map((style) => {
      const casing = style === "casing";
      const batch = new LineBatch(style, casing ? this.casing : this.colour);
      batch.material.depthTest = depthTest;
      batch.material.depthWrite = false;
      // in the transparent list (opacity stays 1): drawn after the ghost of the references
      batch.material.transparent = true;
      batch.lines.renderOrder = casing ? CASING_ORDER : LINE_ORDER;
      batch.lines.name = `selection ${style}`;
      batch.lines.matrixAutoUpdate = false; // the matrix is the pose of the frame (`pose`)
      this.group.add(batch.lines);
      return batch;
    });
  }
}
