// The drawn craft: the objects of the parts, of their lattices and of the references of the
// session, in one group in body axes. `sync` keeps them equal to the session: it makes an
// object only for a new digest of a part or of a lattice, or a new reference message, and it
// frees each object that goes. The visible flags are
// those of the layer state: the page applies them after each sync (show.ts).
import { Group } from "three/webgpu";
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

  /** The meshes of each reference that is drawn (one for each group), by its name. */
  get references(): ReadonlyMap<string, ReferenceMeshes> {
    return this.referenceMeshes;
  }

  /** Make the objects equal to the session: a part of `scene` whose arrays have the digest of
   *  the scene (a part with no digest is not drawn): the arrays of its `part` message (the
   *  same arrays, no copy), with the colour of the place of that part in the scene; the
   *  lattice of a drawn part whose `lattice` message came; and each reference that was read.
   *  A part that the scene names with a new digest whose arrays did not come yet keeps its old
   *  object (and its lattice): the new object replaces it in the sync after the `part` message,
   *  so no frame shows the craft with no such part. A part that the scene does not name, or
   *  names with no digest, goes at once. True when an object was added or removed. */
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
      if (part.digest === null) return;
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
    for (const [name, { index, data }] of wanted) {
      if (this.partObjects.has(name)) continue;
      const part = scene!.parts[index];
      const colour = this.colours[index % this.colours.length];
      const objects = partObjects(part, data.arrays, colour);
      this.group.add(objects.loft, objects.outlines);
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
        this.group.add(objects.lattice);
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
    return changed;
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
  }
}
