// The layers of the view (design 9.5): for all parts and for each part, the loft, the lattice,
// the outlines of the stations, the frames, the points and the hinge lines; the marks of the
// mass, of the radars and of the propellers (page redesign 13.2); the grid and the axis lines
// (design 5 of the view tools, view/grid.ts); the calm-water plane of a live pose (design 8.3 of
// the live desk, view/water.ts); for each reference and each
// of its groups, a switch. The layer state is the one owner of the `visible` flag of
// each drawn object: the page applies it after each sync of the view (view/show.ts).
//
// Isolate is its own state: it hides the parts that are not isolated, and it does not change
// the switches.
//
// The eyes of the rows of SOURCES are their own state too: an eye that is off hides each thing
// of the `shows` of its row (the parts that are built from the file, its references), also a
// selected one, and it does not change the switches. The eyes stay off across pictures and
// errors. In the tab of a source file (state/tabs.svelte.ts), `only` holds the things of that
// file: nothing else shows (view/show.ts).
import type { TreeNode } from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";

export type LayerName =
  | "loft"
  | "lattice"
  | "outlines"
  | "frames"
  | "points"
  | "hinges"
  | "mass"
  | "grid"
  | "water";

/** The layers of the parts in the order of the panel. The layers `mass`, `grid` and `water` are
 *  apart: they are not layers of a part. */
export const LAYER_NAMES: readonly LayerName[] = [
  "loft",
  "lattice",
  "outlines",
  "frames",
  "hinges",
  "points",
];

/** The layers at the start. `points` is off in this plan: no point is drawn. The grid and the
 *  axes are on (design 5 of the view tools). The water plane is on: it shows only while the
 *  view draws a live pose (design 8.3 of the live desk). */
export const DEFAULT_LAYERS: Readonly<Record<LayerName, boolean>> = {
  loft: true,
  lattice: false,
  outlines: true,
  frames: false,
  points: false,
  hinges: false,
  mass: false,
  grid: true,
  water: true,
};

/** The layers that this plan cannot draw: their switch stays off. */
export const NOT_DRAWN: readonly LayerName[] = ["points"];

type ReferenceLayers = { visible: boolean; groups: Record<string, boolean> };

export class Layers {
  /** The layers of all parts. */
  all = $state<Record<LayerName, boolean>>({ ...DEFAULT_LAYERS });
  /** The layers that a part sets for itself, by the name of the part. */
  parts = $state<Record<string, Partial<Record<LayerName, boolean>>>>({});
  /** Each reference that came, by its name, with its groups. */
  references = $state<Record<string, ReferenceLayers>>({});
  /** The isolated things (keys of `craft.things`), or null: no isolation. */
  isolated = $state.raw<readonly string[] | null>(null);
  /** The things that the eye of each row of SOURCES shows or hides (`TreeNode.shows`), by the
   *  id of the row: of the last tree. */
  shows = $state.raw<Readonly<Record<string, readonly string[]>>>({});
  /** The ids of the rows whose eye is off. */
  eyesOff = $state.raw<readonly string[]>([]);
  /** The things that the tab shows (the things of its source file), or null: no limit. */
  only = $state.raw<readonly string[] | null>(null);

  /** The layer `layer` for `part` (or for all when `part` is not given): the value of the
   *  part wins when it is set. */
  visibleOf(layer: LayerName, part?: string): boolean {
    if (NOT_DRAWN.includes(layer)) return false;
    const own = part === undefined ? undefined : this.parts[part]?.[layer];
    return own ?? this.all[layer];
  }

  /** Set `layer` for all parts, or for `part` only. A layer that is not drawn stays off. */
  set(layer: LayerName, on: boolean, part?: string): void {
    if (NOT_DRAWN.includes(layer)) return;
    if (part === undefined) this.all[layer] = on;
    else this.parts[part] = { ...this.parts[part], [layer]: on };
  }

  /** The layers that `part` sets for itself. */
  ofPart(part: string): Partial<Record<LayerName, boolean>> {
    return { ...this.parts[part] };
  }

  /** The part follows the layers of all again. */
  clearPart(part: string): void {
    delete this.parts[part];
  }

  /** Follow the references of the session: a new reference is on (`referenceVisible`), a new group
   *  takes the visibility of the message; a known one keeps the choice of the person; a reference
   *  that goes is forgotten. A reference with an error has no group. */
  takeReferences(references: ReadonlyMap<string, ReferenceData>): void {
    for (const name of Object.keys(this.references)) {
      if (!references.has(name)) delete this.references[name];
    }
    for (const [name, { message }] of references) {
      const known = this.references[name];
      const groups: Record<string, boolean> = {};
      for (const group of "groups" in message ? message.groups : []) {
        groups[group.name] = known?.groups[group.name] ?? group.visible;
      }
      this.references[name] = { visible: this.referenceVisible(name), groups };
    }
  }

  /** The names of the references that came. */
  referenceNames(): string[] {
    return Object.keys(this.references);
  }

  /** The switch of the reference `name`: the choice of the person, else on (the one place of
   *  the switch of a new reference). */
  referenceVisible(name: string): boolean {
    return this.references[name]?.visible ?? true;
  }

  /** The switch of the group itself (the switch of its reference is apart). */
  groupVisible(name: string, group: string): boolean {
    return this.references[name]?.groups[group] ?? true;
  }

  setReference(name: string, on: boolean): void {
    const known = this.references[name];
    if (known) known.visible = on;
  }

  setGroup(name: string, group: string, on: boolean): void {
    const known = this.references[name];
    if (known && group in known.groups) known.groups[group] = on;
  }

  /** Show only `things` (and what a frame of them carries); the switches stay. */
  isolate(things: readonly string[]): void {
    this.isolated = things.length > 0 ? [...things] : null;
  }

  showAll(): void {
    this.isolated = null;
  }

  /** The rows with an eye of a new tree, with their `shows`. The eyes that are off stay off. */
  takeShows(tree: readonly TreeNode[]): void {
    const found: Record<string, readonly string[]> = {};
    const walk = (nodes: readonly TreeNode[]) => {
      for (const node of nodes) {
        if (node.shows !== null) found[node.id] = node.shows;
        walk(node.children);
      }
    };
    walk(tree);
    this.shows = found;
  }

  /** The eye of the row `id`: true (on), false (off), or null when the row has no eye. */
  eyeOf(id: string): boolean | null {
    if (!(id in this.shows)) return null;
    return !this.eyesOff.includes(id);
  }

  /** Set the eye of the row `id`. A row with no eye has no change. */
  eye(id: string, on: boolean): void {
    if (this.eyeOf(id) === null) return;
    const others = this.eyesOff.filter((each) => each !== id);
    this.eyesOff = on ? others : [...others, id];
  }

  /** The things that the eyes that are off hide, in the order of the rows. */
  hidden(): Set<string> {
    return new Set(
      Object.entries(this.shows).flatMap(([id, things]) =>
        this.eyesOff.includes(id) ? things : [],
      ),
    );
  }

  /** Keep only the isolated things that are in `names` (the things of a new craft); no
   *  isolated thing left ends the isolation. */
  keepIsolated(names: Iterable<string>): void {
    if (this.isolated === null) return;
    const have = new Set(names);
    const kept = this.isolated.filter((thing) => have.has(thing));
    if (kept.length === this.isolated.length) return;
    this.isolated = kept.length > 0 ? kept : null;
  }
}
