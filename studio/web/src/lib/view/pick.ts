// The pick in the 3-D view (design 9.5): the shown thing under the cursor, on the lofts of the
// parts and on the references, with the search trees of three-mesh-bvh.
//
// The rule (a ruling of the run; it differs from "the nearest thing" of design 9.5): a SHOWN
// PART under the cursor wins over a reference at any depth. A reference is picked only where no
// shown part is on the ray. Reason: the reference is drawn as a transparent ghost so that the
// parts show through it, and a person who clicks a part that he sees must get that part. Thus a
// group of a CAD reference in front of a part is picked only when the loft of that part is
// switched off (or hidden by an isolation). Between two parts the nearer wins; between two
// reference groups the nearer wins. The hover uses the same rule.
//
// Only the loft of a part is picked (not its lattice, outlines or marks). What is hidden is not
// picked: `Shown` comes from the same layer state and isolation as the visible flags
// (show.ts, `shownOf`). The three.js Raycaster does not look at `visible`, and the group meshes
// of a reference share one geometry (a hidden group has an invisible material), so the test is
// made here, by name.
//
// Axes. The ray is in view axes (the world of the stage). The geometry of each drawn object is
// in body axes and the object has no transform of its own under the turned root, so the hit
// point in the frame of the object is the point in body axes.
//
// three-mesh-bvh patches the prototypes of `Mesh` and `BufferGeometry` of the package `three`.
// `three/webgpu` uses the same classes (both builds import them from `three.core.js`): one copy
// of each class is in the bundle, and each mesh of the page gets the fast raycast.
import {
  acceleratedRaycast,
  computeBoundsTree,
  disposeBoundsTree,
} from "three-mesh-bvh";
import {
  BufferGeometry,
  DoubleSide,
  Mesh,
  MeshBasicNodeMaterial,
  Raycaster,
  type Intersection,
  type Ray,
} from "three/webgpu";
import type { Vec3 } from "./camera.ts";
import type { PartObjects } from "./parts.ts";
import type { ReferenceMeshes } from "./references.ts";

Mesh.prototype.raycast = acceleratedRaycast;
BufferGeometry.prototype.computeBoundsTree = computeBoundsTree;
BufferGeometry.prototype.disposeBoundsTree = disposeBoundsTree;

/** A pick: a part by its final name, or a group of a reference. `point`: body axes, metres. */
export type Hit =
  | { kind: "part"; name: string; point: Vec3 }
  | { kind: "reference"; name: string; group: string; point: Vec3 };

/** What the view shows now (show.ts, `shownOf`). */
export type Shown = {
  /** True when the loft of the part is shown. */
  loft(part: string): boolean;
  /** True when the group of the reference is shown (the reference and the group are on). */
  group(reference: string, group: string): boolean;
};

/** Build the search tree of `geometry`; the index stays as the server sent it (`indirect`).
 *  The time of the build in milliseconds. */
export function buildTree(geometry: BufferGeometry): number {
  const start = performance.now();
  geometry.computeBoundsTree({ indirect: true });
  return performance.now() - start;
}

/** Free the search tree of `geometry`, when it has one. */
export function freeTree(geometry: BufferGeometry): void {
  if (geometry.boundsTree) geometry.disposeBoundsTree();
}

const raycaster = new Raycaster();
/** The mesh that tests the triangles of a reference: one time for all its groups, on both
 *  sides (each group mesh has the invisible material of the other groups). */
const EMPTY = new BufferGeometry();
const probe = new Mesh(EMPTY, new MeshBasicNodeMaterial({ side: DoubleSide }));

/** A click may test a reference that has no search tree yet (each of its triangles, one
 *  time); a hover, at each frame, tests only the references that have their tree. */
export type PickMode = "click" | "hover";

/** The shown thing on `ray` (view axes) by the rule above, or null. The world matrices must be
 *  current. */
export function nearest(
  ray: Ray,
  parts: ReadonlyMap<string, Pick<PartObjects, "loft">>,
  references: ReadonlyMap<string, ReferenceMeshes>,
  shown: Shown,
  mode: PickMode = "click",
): Hit | null {
  raycaster.ray.copy(ray);
  let part: Hit | null = null;
  let distance = Infinity;
  raycaster.firstHitOnly = true;
  for (const [name, { loft }] of parts) {
    if (!shown.loft(name)) continue;
    const hits: Intersection[] = [];
    loft.raycast(raycaster, hits);
    const hit = closest(hits);
    if (hit === null || hit.distance >= distance) continue;
    distance = hit.distance;
    part = { kind: "part", name, point: bodyPoint(loft, hit) };
  }
  if (part !== null) return part; // a shown part wins at any depth
  // each hit on the ray: the nearest one may be in a hidden group
  let reference: Hit | null = null;
  raycaster.firstHitOnly = false;
  for (const [name, meshes] of references) {
    const groupOf = shownGroups(name, meshes, shown);
    if (groupOf.size === 0) continue;
    const any = meshes.values().next().value!;
    if (mode === "hover" && !any.geometry.boundsTree) continue;
    probe.geometry = any.geometry;
    probe.matrixWorld.copy(any.matrixWorld);
    const hits: Intersection[] = [];
    probe.raycast(raycaster, hits);
    hits.sort((a, b) => a.distance - b.distance);
    for (const hit of hits) {
      if (hit.distance >= distance) break;
      const group = groupOf.get(drawGroup(any.geometry, hit.faceIndex));
      if (group === undefined) continue;
      distance = hit.distance;
      reference = {
        kind: "reference",
        name,
        group,
        point: bodyPoint(any, hit),
      };
      break;
    }
  }
  probe.geometry = EMPTY; // the probe keeps no geometry of the view
  return reference;
}

/** The shown groups of a reference: the name of each, by the index of its draw group. */
function shownGroups(
  reference: string,
  meshes: ReferenceMeshes,
  shown: Shown,
): Map<number, string> {
  const groups = new Map<number, string>();
  for (const [group, mesh] of meshes) {
    if (shown.group(reference, group))
      groups.set(mesh.userData.group as number, group);
  }
  return groups;
}

/** The index of the draw group that holds the triangle `face` (-1 for none). */
function drawGroup(
  geometry: BufferGeometry,
  face: number | null | undefined,
): number {
  if (face === null || face === undefined) return -1;
  const first = face * 3;
  const group = geometry.groups.find(
    (g) => first >= g.start && first < g.start + g.count,
  );
  return group?.materialIndex ?? -1;
}

function closest(hits: Intersection[]): Intersection | null {
  let best: Intersection | null = null;
  for (const hit of hits)
    if (best === null || hit.distance < best.distance) best = hit;
  return best;
}

/** The hit point in the frame of `object`: body axes. */
function bodyPoint(object: Mesh, hit: Intersection): Vec3 {
  const p = object.worldToLocal(hit.point.clone());
  return [p.x, p.y, p.z];
}

/** The text of a hover: the final name of a part, or `<reference>: <group>`. */
export function hoverText(hit: Hit): string {
  return hit.kind === "part" ? hit.name : `${hit.name}: ${hit.group}`;
}

/** The text of the small box of a pick on a reference: its group and the point, 3 decimals. */
export function pointText(hit: Extract<Hit, { kind: "reference" }>): string {
  const [x, y, z] = hit.point.map(decimals3);
  return `${hit.name}: ${hit.group} at (${x}, ${y}, ${z}) m body axes`;
}

/** The full values of the point, for the title of the box. */
export function pointTitle(point: Vec3): string {
  return `(${point.join(", ")}) m body axes`;
}

function decimals3(value: number): string {
  const text = value.toFixed(3);
  return text === "-0.000" ? "0.000" : text;
}
