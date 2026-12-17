// The drawn craft: the objects of the parts, of their lattices and of the references of the
// session, in one group in body axes. `sync` keeps them equal to the session: it makes an
// object only for a new digest of a part or of a lattice, or a new reference message, and it
// frees each object that goes. The visible flags are
// those of the layer state: the page applies them after each sync (show.ts).
//
// The group has one group for each frame of the scene (ruling L7 of the live desk plan): the
// loft, the outlines and the lattice of a part are in the group of the frame of the part. The
// frame groups are side by side in the group of the craft (not one in the other): the motion of
// a frame (`live_pose`, `FrameTree.motion`) is in body axes from its place at zero joint
// angles, not from its parent. The arrays of a part are at zero joint angles, so a frame group
// at the identity draws them as the server sent them, and `applyPose` (live_pose.ts) sets the
// matrix of each frame group to the motion of its frame. A reference has no frame: it stays in
// the group of the craft.
import { Group, type Matrix4 } from "three/webgpu";
import type {
  LatticeData,
  PartData,
  ReferenceData,
} from "#lib/link/session.svelte.ts";
import type { Removed } from "#lib/state/pointed.svelte.ts";
import {
  disposeLines,
  disposePart,
  latticeObject,
  partObjects,
  type PartObjects,
} from "./parts.ts";
import { buildTree } from "./pick.ts";
import type { CraftScene } from "./sets.ts";
import {
  disposeReference,
  referenceObjects,
  TREE_LATER_TRIANGLES,
  type ReferenceMeshes,
} from "./references.ts";

/** The colours of the parts and of the ghost when the page gives none (the values of theme.css). */
const PART_COLOURS = [
  "#cc6677",
  "#332288",
  "#117733",
  "#4e91b1",
  "#882255",
  "#299484",
  "#8e8e25",
  "#aa4499",
];
const GHOST_COLOUR = "#5f6975";

/** Run `job` after the next frame, when the page is idle. The result cancels it. */
export type Later = (job: () => void) => () => void;

/** After the next animation frame (the first draw), in an idle callback (a timer where the
 *  browser has none). */
export const afterFirstFrame: Later = (job) => {
  let idle: (() => void) | null = null;
  const frame = requestAnimationFrame(() => {
    if (typeof requestIdleCallback === "function") {
      const handle = requestIdleCallback(job, { timeout: 1000 });
      idle = () => cancelIdleCallback(handle);
    } else {
      const handle = setTimeout(job, 0);
      idle = () => clearTimeout(handle);
    }
  });
  return () => {
    cancelAnimationFrame(frame);
    idle?.();
  };
};

export class CraftView {
  /** The objects, in body axes. The page adds the group to the group of the arrays
   *  (drawing.ts). */
  readonly group = new Group();

  private readonly partObjects = new Map<string, PartObjects>();
  private readonly frameGroups = new Map<string, Group>();
  private readonly partDigests = new Map<string, string>();
  private readonly latticeDigests = new Map<string, string>();
  private readonly referenceMeshes = new Map<string, ReferenceMeshes>();
  private readonly referenceMessages = new Map<
    string,
    ReferenceData["message"]
  >();
  private readonly colours: readonly string[];
  private readonly ghost: string;
  private readonly later: Later;
  /** The cancel of each search tree of a reference that waits for its build. */
  private readonly treesLater = new Map<string, () => void>();
  /** The time of the build of the search tree of each reference, ms (a measure). */
  readonly treeMs = new Map<string, number>();
  /** The parts and the references that the last sync removed or made again (by name). */
  removed: Removed = { parts: new Set(), references: new Set() };

  /** `colours`: the colours of the parts (part k of the scene gets colour k mod their count);
   *  `ghost`: the colour of the references; `later`: when a large reference gets its search
   *  tree. */
  constructor(
    colours: readonly string[] = PART_COLOURS,
    ghost: string = GHOST_COLOUR,
    later: Later = afterFirstFrame,
  ) {
    this.later = later;
    this.group.name = "craft";
    this.colours = colours.length > 0 ? colours : PART_COLOURS;
    this.ghost = ghost;
  }

  /** The objects of each part that is drawn, by its name. */
  get parts(): ReadonlyMap<string, PartObjects> {
    return this.partObjects;
  }

  /** The group of each frame, by its name: a frame of the scene, or the frame of a drawn part.
   *  Its matrix is the motion of the frame (the identity with no pose: live_pose.ts). */
  get frames(): ReadonlyMap<string, Group> {
    return this.frameGroups;
  }

  /** The matrix of the group of the frame `name` (body axes), or null when the view has no
   *  such frame. The marks of the frame follow it (live_pose.ts, `poseView`). A bound function:
   *  a pose gives it to the marks with no new closure. */
  readonly matrixOf = (name: string): Matrix4 | null =>
    this.frameGroups.get(name)?.matrix ?? null;

  /** The meshes of each reference that is drawn (one for each group), by its name. */
  get references(): ReadonlyMap<string, ReferenceMeshes> {
    return this.referenceMeshes;
  }

  /** Make the objects equal to the session: a part of `scene` whose arrays have the digest of
   *  the scene: the arrays of its `part` message (the same arrays, no copy), with the colour
   *  of the place of that part in the scene; the lattice of a drawn part whose `lattice`
   *  message came; and each reference that was read. A part that the scene names with a new
   *  digest whose arrays did not come yet keeps its old object (and its lattice): the new
   *  object replaces it in the sync after the `part` message, so no frame shows the craft
   *  with no such part. A part that the scene does not name goes at once. True when an object
   *  was added or removed. */
  sync(
    scene: CraftScene | null,
    parts: ReadonlyMap<string, PartData>,
    lattices: ReadonlyMap<string, LatticeData>,
    references: ReadonlyMap<string, ReferenceData>,
  ): boolean {
    let changed = false;
    const removed = { parts: new Set<string>(), references: new Set<string>() };
    this.removed = removed;
    // the place of each drawn part in the scene: it gives its colour
    const wanted = new Map<string, { index: number; data: PartData }>();
    // the parts whose arrays of the digest of the scene did not come yet
    const waiting = new Set<string>();
    (scene?.parts ?? []).forEach((part, index) => {
      const data = parts.get(part.name);
      if (data?.digest === part.digest) wanted.set(part.name, { index, data });
      else waiting.add(part.name);
    });
    for (const [name, objects] of this.partObjects) {
      if (waiting.has(name)) continue; // the old object stays until the new arrays come
      if (wanted.get(name)?.data.digest === this.partDigests.get(name))
        continue;
      disposePart(objects);
      this.partObjects.delete(name);
      this.partDigests.delete(name);
      this.latticeDigests.delete(name);
      removed.parts.add(name);
      changed = true;
    }
    // a group for each frame of the scene (also a frame with no part: its marks follow it)
    for (const frame of scene?.frames ?? []) this.frameGroup(frame.name);
    for (const [name, { index, data }] of wanted) {
      const part = scene!.parts[index];
      const kept = this.partObjects.get(name);
      if (kept !== undefined) {
        // the same arrays on another frame (the frame is not in the digest): move the objects
        const group = this.frameGroup(part.frame);
        if (kept.loft.parent !== group) {
          group.add(kept.loft, kept.outlines);
          if (kept.lattice !== null) group.add(kept.lattice);
          changed = true;
        }
        continue;
      }
      const colour = this.colours[index % this.colours.length];
      const objects = partObjects(part, data.arrays, colour);
      this.frameGroup(part.frame).add(objects.loft, objects.outlines);
      this.partObjects.set(name, objects);
      this.partDigests.set(name, data.digest);
      changed = true;
    }
    for (const [name, objects] of this.partObjects) {
      if (waiting.has(name)) continue; // an old object keeps its lattice
      const lattice = lattices.get(name);
      if (lattice?.digest === this.latticeDigests.get(name)) continue;
      if (objects.lattice !== null) disposeLines(objects.lattice);
      objects.lattice = null;
      this.latticeDigests.delete(name);
      if (lattice !== undefined) {
        const k = wanted.get(name)!.index;
        objects.lattice = latticeObject(
          name,
          lattice.arrays,
          this.colours[k % this.colours.length],
        );
        // in the group of its loft (the frame of the part)
        (objects.loft.parent ?? this.group).add(objects.lattice);
        this.latticeDigests.set(name, lattice.digest);
      }
      changed = true;
    }
    for (const [name, meshes] of this.referenceMeshes) {
      if (references.get(name)?.message === this.referenceMessages.get(name)) {
        continue;
      }
      this.treesLater.get(name)?.();
      this.treesLater.delete(name);
      disposeReference(meshes);
      this.referenceMeshes.delete(name);
      this.referenceMessages.delete(name);
      removed.references.add(name);
      changed = true;
    }
    for (const [name, data] of references) {
      if (this.referenceMeshes.has(name)) continue;
      if (data.arrays === null || "error" in data.message) continue;
      const meshes = referenceObjects(data.message, data.arrays, this.ghost);
      for (const mesh of meshes.values()) this.group.add(mesh);
      this.tree(name, meshes);
      this.referenceMeshes.set(name, meshes);
      this.referenceMessages.set(name, data.message);
      changed = true;
    }
    // a frame that the scene does not have and that holds no object goes
    const frames = new Set((scene?.frames ?? []).map((frame) => frame.name));
    for (const [name, group] of this.frameGroups) {
      if (frames.has(name) || group.children.length > 0) continue;
      group.removeFromParent();
      this.frameGroups.delete(name);
      changed = true;
    }
    return changed;
  }

  /** The group of the frame `name`, made the first time (at the identity, no matrix from its
   *  place: `applyPose` sets the whole matrix). */
  private frameGroup(name: string): Group {
    let group = this.frameGroups.get(name);
    if (group === undefined) {
      group = new Group();
      group.name = `frame:${name}`;
      group.matrixAutoUpdate = false;
      this.group.add(group);
      this.frameGroups.set(name, group);
    }
    return group;
  }

  /** The search tree of the one geometry of a reference: now for a small one, after the next
   *  frame for a large one (a pick before it tests each triangle: the plain raycast). */
  private tree(name: string, meshes: ReferenceMeshes): void {
    const geometry = meshes.values().next().value?.geometry;
    if (geometry === undefined) return;
    const build = () => {
      this.treesLater.delete(name);
      this.treeMs.set(name, buildTree(geometry));
    };
    if ((geometry.getIndex()?.count ?? 0) / 3 <= TREE_LATER_TRIANGLES) build();
    else this.treesLater.set(name, this.later(build));
  }

  /** Free each object; the group stays, empty. */
  dispose(): void {
    for (const cancel of this.treesLater.values()) cancel();
    this.treesLater.clear();
    for (const objects of this.partObjects.values()) disposePart(objects);
    for (const meshes of this.referenceMeshes.values())
      disposeReference(meshes);
    this.partObjects.clear();
    this.partDigests.clear();
    this.latticeDigests.clear();
    this.referenceMeshes.clear();
    this.referenceMessages.clear();
    for (const group of this.frameGroups.values()) group.removeFromParent();
    this.frameGroups.clear();
  }
}
