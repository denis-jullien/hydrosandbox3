// The objects of one part: its loft, its lattice and the outlines of its stations. Each array
// is used as the server sent it, in body axes (+x forward, +y starboard, +z down).
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  Mesh,
  MeshStandardNodeMaterial,
  type ColorRepresentation,
} from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import type { PartArrays, ScenePart } from "#lib/link/protocol.ts";
import { LineBatch } from "./lines.ts";
import { buildTree, freeTree } from "./pick.ts";

export type PartObjects = {
  loft: Mesh<BufferGeometry, MeshStandardNodeMaterial>;
  lattice: LineSegments2;
  outlines: LineSegments2;
  /** The segments of the outlines of the stations (outline.ts draws them for a selection). */
  sections: Float32Array;
};

/** The colour of a part when the page gives none. */
const NO_COLOUR = "#bbbbbb";

/** The loft (a mesh, with its search tree for the pick), the lattice (the four edges of each ring of corners) and the outlines
 *  (one closed line for each station) of a part. The outlines are on the loft: dark against
 *  its colour. The lattice is inside the loft: the colour of the part. A part with no lattice (a pod) gets an empty lattice that is not drawn. */
export function partObjects(
  part: ScenePart,
  arrays: PartArrays,
  colour: ColorRepresentation = NO_COLOUR,
): PartObjects {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(arrays.loft_points, 3));
  geometry.setIndex(new BufferAttribute(arrays.loft_triangles, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  buildTree(geometry); // a few thousand triangles: some milliseconds
  const material = new MeshStandardNodeMaterial({
    color: new Color(colour),
    roughness: 0.6,
    metalness: 0,
    side: DoubleSide, // the view can be inside an open end
  });
  const loft = new Mesh(geometry, material);
  loft.name = part.name;

  const ink = new Color(colour).multiplyScalar(0.35);
  const lattice = new LineBatch("lattice", colour); // inside the loft: seen with no loft
  lattice.set(latticeSegments(arrays.lattice_corners));
  lattice.lines.name = `${part.name}:lattice`;
  const outlines = new LineBatch("outline", ink);
  const sections = outlineSegments(
    arrays.outline_points,
    arrays.outline_starts,
  );
  outlines.set(sections);
  outlines.lines.name = `${part.name}:outlines`;
  return { loft, lattice: lattice.lines, outlines: outlines.lines, sections };
}

/** Free the geometries and the materials of the objects of a part. */
export function disposePart(objects: PartObjects): void {
  objects.loft.removeFromParent();
  freeTree(objects.loft.geometry);
  objects.loft.geometry.dispose();
  objects.loft.material.dispose();
  for (const lines of [objects.lattice, objects.outlines]) {
    lines.removeFromParent();
    lines.geometry.dispose();
    lines.material.dispose();
  }
}

/** The segments of the lattice: for each ring of four corners (r, 4, 3), the edges 0-1, 1-2,
 *  2-3 and 3-0. */
export function latticeSegments(
  corners: Float32Array | undefined,
): Float32Array {
  if (corners === undefined) return new Float32Array(0);
  const rings = corners.length / 12;
  const segments = new Float32Array(rings * 4 * 6);
  for (let ring = 0; ring < rings; ring += 1) {
    for (let edge = 0; edge < 4; edge += 1) {
      const a = (ring * 4 + edge) * 3;
      const b = (ring * 4 + ((edge + 1) % 4)) * 3;
      const at = (ring * 4 + edge) * 6;
      segments.set(corners.subarray(a, a + 3), at);
      segments.set(corners.subarray(b, b + 3), at + 3);
    }
  }
  return segments;
}

/** The segments of the outlines: outline `j` is the points `starts[j]` to `starts[j + 1]`, a
 *  closed line (its last point joins its first). */
export function outlineSegments(
  points: Float32Array,
  starts: Uint32Array,
): Float32Array {
  const segments = new Float32Array((points.length / 3) * 6);
  let at = 0;
  for (let j = 0; j + 1 < starts.length; j += 1) {
    const first = starts[j];
    const end = starts[j + 1];
    if (end - first < 2) continue;
    for (let i = first; i < end; i += 1) {
      const next = i + 1 < end ? i + 1 : first;
      segments.set(points.subarray(i * 3, i * 3 + 3), at);
      segments.set(points.subarray(next * 3, next * 3 + 3), at + 3);
      at += 6;
    }
  }
  return segments.subarray(0, at);
}
