// The objects of one reference: one geometry, one draw group and one mesh for each group of the
// file. The reference is a ghost: one flat colour, 35 % opaque, no depth write, drawn after the
// lofts, so that the lofts stay readable through it.
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  Mesh,
  MeshBasicNodeMaterial,
  type ColorRepresentation,
} from "three/webgpu";
import type { ReferenceArrays, ReferenceRead } from "#lib/link/protocol.ts";
import { freeTree } from "./pick.ts";

/** The opacity of the ghost. */
export const GHOST_OPACITY = 0.35;
/** The draw order of the ghost: after the lofts (0) and the lines (1, 2). */
const GHOST_ORDER = 3;
const NO_COLOUR = "#5f6975";
/** A reference of more triangles than this gets its search tree after its first frame (its
 *  build takes more than about 0.1 s); a smaller one gets it when it is made (craft.ts). */
export const TREE_LATER_TRIANGLES = 100_000;

/** The meshes of a reference, by the name of their group. */
export type ReferenceMeshes = Map<
  string,
  Mesh<BufferGeometry, MeshBasicNodeMaterial[]>
>;

/** A mesh for each group of the reference, by the name of the group. The meshes share one
 *  geometry; mesh `k` draws only the group `k` (the materials of the other groups are not
 *  visible). A group with `visible: false` in the file starts hidden. */
export function referenceObjects(
  reference: ReferenceRead,
  arrays: ReferenceArrays,
  colour: ColorRepresentation = NO_COLOUR,
): ReferenceMeshes {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(arrays.points, 3));
  geometry.setIndex(new BufferAttribute(arrays.triangles, 1));
  geometry.computeBoundingSphere();
  reference.groups.forEach((group, index) =>
    geometry.addGroup(group.first * 3, group.count * 3, index),
  );
  const ghost = new MeshBasicNodeMaterial({
    color: new Color(colour),
    transparent: true,
    opacity: GHOST_OPACITY,
    depthWrite: false,
    side: DoubleSide,
    // pushed back a little: where the ghost lies on a loft (a CAD copy of a part) the loft
    // wins the depth test, so the loft does not flicker with spots of the ghost
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 4,
  });
  const hidden = new MeshBasicNodeMaterial({ visible: false });
  const meshes: ReferenceMeshes = new Map();
  reference.groups.forEach((group, index) => {
    const materials = reference.groups.map((_, k) =>
      k === index ? ghost : hidden,
    );
    const mesh = new Mesh(geometry, materials);
    mesh.name = `${reference.name}:${group.name}`;
    mesh.userData.group = index; // its material and its draw group in the geometry
    mesh.visible = group.visible;
    mesh.renderOrder = GHOST_ORDER;
    meshes.set(group.name, mesh);
  });
  return meshes;
}

/** Free the geometry (with its search tree) and the materials of the meshes of a reference,
 *  each one time (the meshes share them). */
export function disposeReference(meshes: ReferenceMeshes): void {
  const geometries = new Set<BufferGeometry>();
  const materials = new Set<MeshBasicNodeMaterial>();
  for (const mesh of meshes.values()) {
    mesh.removeFromParent();
    geometries.add(mesh.geometry);
    for (const material of mesh.material) materials.add(material);
  }
  for (const geometry of geometries) {
    freeTree(geometry);
    geometry.dispose();
  }
  for (const material of materials) material.dispose();
}
