// The drawn craft: the objects of the parts and of the references of the session, in one group
// in body axes. `sync` keeps them equal to the session: it makes an object only for a new part
// hash or a new reference message, and it frees each object that goes. The visible flags are
// those of the layer state: the page applies them after each sync (show.ts).
import { Group } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { PartData, ReferenceData } from "#lib/link/session.svelte.ts";
import { disposePart, partObjects, type PartObjects } from "./parts.ts";
import {
  disposeReference,
  referenceObjects,
  type ReferenceMeshes,
} from "./references.ts";

/** The colours of the parts and of the ghost when the page gives none (the values of theme.css). */
const PART_COLOURS = [
  "#77aadd",
  "#ee8866",
  "#eedd88",
  "#ffaabb",
  "#99ddff",
  "#44bb99",
  "#bbcc33",
  "#aaaa00",
];
const GHOST_COLOUR = "#dddddd";

export class CraftView {
  /** The objects, in body axes. The page adds the group to the root of the stage. */
  readonly group = new Group();

  private readonly partObjects = new Map<string, PartObjects>();
  private readonly partHashes = new Map<string, string>();
  private readonly referenceMeshes = new Map<string, ReferenceMeshes>();
  private readonly referenceMessages = new Map<
    string,
    ReferenceData["message"]
  >();
  private readonly colours: readonly string[];
  private readonly ghost: string;

  /** `colours`: the colours of the parts (part k of the scene gets colour k mod their count);
   *  `ghost`: the colour of the references. */
  constructor(
    colours: readonly string[] = PART_COLOURS,
    ghost: string = GHOST_COLOUR,
  ) {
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

  /** Make the objects equal to the session: a part of `scene` whose arrays have the hash of
   *  the scene, and each reference that was read. True when an object was added or removed. */
  sync(
    scene: SceneMessage | null,
    parts: ReadonlyMap<string, PartData>,
    references: ReadonlyMap<string, ReferenceData>,
  ): boolean {
    let changed = false;
    const wanted = new Map<string, { index: number; data: PartData }>();
    (scene?.parts ?? []).forEach((part, index) => {
      const data = parts.get(part.name);
      if (data && data.hash === part.hash)
        wanted.set(part.name, { index, data });
    });
    for (const [name, objects] of this.partObjects) {
      if (wanted.get(name)?.data.hash === this.partHashes.get(name)) continue;
      disposePart(objects);
      this.partObjects.delete(name);
      this.partHashes.delete(name);
      changed = true;
    }
    for (const [name, { index, data }] of wanted) {
      if (this.partObjects.has(name)) continue;
      const part = scene!.parts[index];
      const colour = this.colours[index % this.colours.length];
      const objects = partObjects(part, data.arrays, colour);
      this.group.add(objects.loft, objects.lattice, objects.outlines);
      this.partObjects.set(name, objects);
      this.partHashes.set(name, data.hash);
      changed = true;
    }
    for (const [name, meshes] of this.referenceMeshes) {
      if (references.get(name)?.message === this.referenceMessages.get(name)) {
        continue;
      }
      disposeReference(meshes);
      this.referenceMeshes.delete(name);
      this.referenceMessages.delete(name);
      changed = true;
    }
    for (const [name, data] of references) {
      if (this.referenceMeshes.has(name)) continue;
      if (data.arrays === null || "error" in data.message) continue;
      const meshes = referenceObjects(data.message, data.arrays, this.ghost);
      for (const mesh of meshes.values()) this.group.add(mesh);
      this.referenceMeshes.set(name, meshes);
      this.referenceMessages.set(name, data.message);
      changed = true;
    }
    return changed;
  }

  /** Free each object; the group stays, empty. */
  dispose(): void {
    for (const objects of this.partObjects.values()) disposePart(objects);
    for (const meshes of this.referenceMeshes.values())
      disposeReference(meshes);
    this.partObjects.clear();
    this.partHashes.clear();
    this.referenceMeshes.clear();
    this.referenceMessages.clear();
  }
}
