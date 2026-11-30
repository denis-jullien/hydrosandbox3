// The boxes for `fit`, in view axes (the world of the stage). `Box3.setFromObject` of three.js
// does not look at `visible`, and the group meshes of a reference share one geometry (each has
// the box of the whole file), so the boxes are made here:
//   - a part counts when one of its objects is shown (loft, lattice or outlines), with the box
//     of its loft (the lattice and the outlines are inside it);
//   - a reference group counts when its mesh is shown, with the box of its own triangles;
//   - the marks (frames, hinges, the mass marks) never count.
// The world matrices must be current (`scene.updateMatrixWorld()`).
import {
  Box3,
  Vector3,
  type BufferGeometry,
  type Material,
  type Mesh,
} from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { CraftView } from "./craft.ts";
import type { MassMarks } from "./mass_marks.ts";
import type { PartObjects } from "./parts.ts";
import { drivenPropellers } from "./sets.ts";

type View = Pick<CraftView, "parts" | "references">;

/** The box of the loft of a part in view axes. */
function loftBox(objects: PartObjects): Box3 {
  const geometry = objects.loft.geometry;
  if (geometry.boundingBox === null) geometry.computeBoundingBox();
  return geometry.boundingBox!.clone().applyMatrix4(objects.loft.matrixWorld);
}

/** The box in view axes of the triangles of the draw group of a reference mesh (its own
 *  group: `userData.group`), kept on the mesh after the first time. */
function groupBox(mesh: Mesh<BufferGeometry, Material[]>): Box3 {
  let local = mesh.userData.box as Box3 | undefined;
  if (local === undefined) {
    local = new Box3();
    const group = mesh.geometry.groups[mesh.userData.group as number];
    const index = mesh.geometry.getIndex();
    const position = mesh.geometry.getAttribute("position");
    const point = new Vector3();
    if (group && index) {
      for (let k = group.start; k < group.start + group.count; k += 1)
        local.expandByPoint(point.fromBufferAttribute(position, index.getX(k)));
    }
    mesh.userData.box = local;
  }
  return local.isEmpty()
    ? local.clone()
    : local.clone().applyMatrix4(mesh.matrixWorld);
}

/** The box of what the view shows: the lofts of the shown parts and the shown groups of the
 *  shown references. */
export function shownBox(view: View): Box3 {
  const box = new Box3();
  for (const objects of view.parts.values()) {
    const { loft, lattice, outlines } = objects;
    if (loft.visible || lattice.visible || outlines.visible)
      box.union(loftBox(objects));
  }
  for (const meshes of view.references.values()) {
    for (const mesh of meshes.values())
      if (mesh.visible) box.union(groupBox(mesh));
  }
  return box;
}

/** The box of `things`: a part is the box of its loft, a reference the box of its shown
 *  groups, a frame its pivot (a point: `fit` gives each side its least extent), a thing with a
 *  mass mark the box of its mark, a shaft the boxes of the discs of its propellers. A servo
 *  has nothing drawn: it adds nothing. `root`: the turned root of the stage. */
export function boxOfThings(
  things: readonly string[],
  view: View,
  marks: Pick<MassMarks, "boxOf">,
  scene: SceneMessage | null,
  root: { localToWorld(v: Vector3): Vector3 },
): Box3 {
  const box = new Box3();
  for (const thing of things) {
    const part = view.parts.get(thing);
    if (part) {
      box.union(loftBox(part));
      continue;
    }
    const mark = marks.boxOf(thing);
    if (mark) {
      box.union(mark);
      continue;
    }
    if (thing.startsWith("references.")) {
      for (const mesh of view.references.get(thing.slice(11))?.values() ?? [])
        if (mesh.visible) box.union(groupBox(mesh));
      continue;
    }
    if (thing.startsWith("frames.")) {
      const frame = scene?.frames.find((f) => f.name === thing.slice(7));
      if (frame)
        box.expandByPoint(root.localToWorld(new Vector3(...frame.pivot)));
      continue;
    }
    for (const propeller of drivenPropellers(scene, thing)) {
      const disc = marks.boxOf(propeller);
      if (disc) box.union(disc);
    }
  }
  return box;
}
