// The objects of one part: its loft, the outlines of its stations and its lattice (when its
// `lattice` message came). Each array is used as the server sent it, in body axes (+x forward,
// +y starboard, +z down).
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
import type {
  LatticeArrays,
  PartArrays,
  ScenePart,
} from "#lib/link/protocol.ts";
import { LineBatch } from "./lines.ts";
import { buildTree, freeTree } from "./pick.ts";

export type PartObjects = {
  loft: Mesh<BufferGeometry, MeshStandardNodeMaterial>;
  /** The lattice; null when the part has no lattice (no `lattice` message came for it). */
  lattice: LineSegments2 | null;
  outlines: LineSegments2;
  /** The segments of the outlines of the stations (outline.ts draws them for a selection). */
  sections: Float32Array;
};

/** The colour of a part when the page gives none. */
const NO_COLOUR = "#bbbbbb";

/** The opacity of a faint loft: when the selection has no loft (a mass, a radar, a propeller,
 *  or the group Mass), the lofts are faint so that the marks read (page redesign 8). */
export const FAINT_OPACITY = 0.25;
/** The share of its ink that the outline of a station of a faint loft keeps (the rest is
 *  white, in the linear space of the colours: 0.7 gives a mid grey): the craft can still be
 *  recognised, and the dark lines do not take the eye from the marks. The line stays opaque:
 *  only its colour changes. */
export const FAINT_OUTLINE = 0.7;

/** The depth bias of the lattice (a polygon offset of its line quads; WebGL2 gives it to
 *  `gl.polygonOffset`, WebGPU to the depth bias of the pipeline): the lattice is drawn nearer
 *  than it is, so that it shows through the skin of its loft (it lies on the mean surface,
 *  half a thickness under the skin). One unit is the smallest step of a depth buffer of 24
 *  bits: with near = d / 100 (camera.ts), -4000 units bring a line at the distance d nearer
 *  by about 0.024 d (96 mm at 4 m, 24 mm at 1 m; less for a line nearer than the target).
 *  A lattice farther than that behind a loft stays hidden. The loft, the outlines and the
 *  references have no bias. */
export const LATTICE_BIAS = { factor: -1, units: -4000 };

/** The loft (a mesh, with its search tree for the pick) and the outlines (one closed line for
 *  each station) of a part, with no lattice (`latticeObject` makes it). The outlines are on the
 *  loft: dark against its colour. */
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
  const outlines = new LineBatch("outline", ink);
  const sections = outlineSegments(
    arrays.outline_points,
    arrays.outline_starts,
  );
  outlines.set(sections);
  outlines.lines.name = `${part.name}:outlines`;
  return { loft, lattice: null, outlines: outlines.lines, sections };
}

/** The lattice of the part `name` (the four edges of each ring of corners), in the colour of
 *  the part. The lattice is inside the loft (on the mean surface): it is drawn with a depth
 *  bias (`LATTICE_BIAS`) so that it shows through the near skin, and show.ts gives it a dark
 *  ink while the loft shows, the colour of the part when it does not. */
export function latticeObject(
  name: string,
  arrays: LatticeArrays,
  colour: ColorRepresentation = NO_COLOUR,
): LineSegments2 {
  const lattice = new LineBatch("lattice", colour); // show.ts sets its colour
  lattice.material.polygonOffset = true;
  lattice.material.polygonOffsetFactor = LATTICE_BIAS.factor;
  lattice.material.polygonOffsetUnits = LATTICE_BIAS.units;
  lattice.set(latticeSegments(arrays.lattice_corners));
  lattice.lines.name = `${name}:lattice`;
  return lattice.lines;
}

/** Free the geometry and the material of lines. */
export function disposeLines(lines: LineSegments2): void {
  lines.removeFromParent();
  lines.geometry.dispose();
  lines.material.dispose();
}

/** Free the geometries and the materials of the objects of a part. */
export function disposePart(objects: PartObjects): void {
  objects.loft.removeFromParent();
  freeTree(objects.loft.geometry);
  objects.loft.geometry.dispose();
  objects.loft.material.dispose();
  if (objects.lattice !== null) disposeLines(objects.lattice);
  disposeLines(objects.outlines);
}

/** The segments of the lattice: for each ring of four corners (r, 4, 3), the edges 0-1, 1-2,
 *  2-3 and 3-0. */
export function latticeSegments(corners: Float32Array): Float32Array {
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
