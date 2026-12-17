// What the view shows: the layer state, the isolation and the selection applied to the drawn
// objects. The layer state is the one owner of each `visible` flag (a LineBatch.set shows its
// lines again): the page calls `applyShown` after each sync of the view and after each change
// of the layers or of the selection. `shownOf` is the one rule of what is shown: the visible
// flags, the outlines, the pick and the hover (pick.ts) and the box of a pick (pointed.svelte.ts)
// use it. It takes the layers, the isolation and the selection (page redesign 8): a selected
// part or reference is shown whatever the isolation, the layers of all parts and the layer of
// the reference say, but its own layers apply (the own loft value of the part, the switch of
// each CAD group of the reference). `mesh` (Mesh or a gate is selected) shows the lattice of
// each part. While the mesh of the picture shown failed (`noMesh`, `meshFailed`), no lattice
// shows: the lattices that the page holds are of the last good mesh, of an older shape.
//
// The eyes of SOURCES and the tab of a source file (state/layers.svelte.ts) come first: a thing
// that an eye that is off hides, or that is not of the file of the tab (`Layers.only`), is not
// shown, also when it is selected (`allowed`). In the tab of a source file no mass mark and no
// mark of a frame shows: they are not of the file.
//
// The mass marks (mass_marks.ts, page redesign 8 and 13.2): the mark of a body, a point mass, a
// radar or a propeller shows when the layer `mass` is on, when its thing is selected, and, for
// the marks of the mass, when the group Mass is selected. When the selection is the group Mass,
// or holds only things with no loft (a point mass, the body, a radar, a propeller), the lofts
// and the outlines of their stations are faint (FAINT_OPACITY and FAINT_OUTLINE of parts.ts) so
// that the marks read. A mark is chosen (it has the look of the selection, mass_marks.ts) when
// its thing is selected. The group Mass and the layer choose no mark.
//
// The selection (sets.ts, `marked`): the main mark of a marked part is its outline
// (outline.ts). The other parts are also drawn a little darker, only when a part is marked (a
// part, a frame with the parts that it carries, a flap with its foil). A marked frame shows its
// mark also when the frames layer is off; a marked flap shows its hinge line as a selected mark
// (marks.ts) also when the hinges layer is off, and its foil has no outline (the flap is not
// the whole foil). The page gives the selected things with what
// a selected actuator moves (sets.ts, `viewedThings`). A marked reference is drawn in SELECTED_REFERENCE,
// more opaque; no part is dimmed for it. The selected row of the tree (a bar at its left) and
// the title of the panel card give the name: the colour is not the only signal.
import { Color, type MeshBasicNodeMaterial } from "three/webgpu";
import type { SolveMessage } from "#lib/link/protocol.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import type { CraftView } from "./craft.ts";
import type { GridAxes } from "./grid.ts";
import { itemsOf, marksOf, type MassMarks } from "./mass_marks.ts";
import type { SceneMarks } from "./marks.ts";
import { FAINT_OPACITY, FAINT_OUTLINE } from "./parts.ts";
import type { Shown } from "./pick.ts";
import { GHOST_OPACITY } from "./references.ts";
import { isolation, marked, thingOfFrame, type CraftScene } from "./sets.ts";

/** The factor of the colour of a part that is not marked while a part is marked: a light dim,
 *  the outline is the main mark. */
export const DIM = 0.7;
/** The factor of the colour of a part for its lattice while its loft shows: a dark ink that
 *  reads on the loft. With no loft the lattice has the colour of
 *  the part, which reads on the light view. The lattice shows through the skin of its loft
 *  (parts.ts, `LATTICE_BIAS`). */
export const LATTICE_INK = 0.45;
/** The colour and the opacity of the ghost of a selected reference: the selection colour
 *  (`--selection-colour` of theme.css), against the slate grey of the ghost. It is not a
 *  colour of a part. */
export const SELECTED_REFERENCE = "#1c58c7";
const SELECTED_OPACITY = 0.55;
const WHITE = new Color("#ffffff");

/** What the layers show: `Shown` (the pick reads it), and the lattice, the section outlines
 *  and the hinge lines of a part. `faint`: the lofts are faint. */
export type ShownLayers = Shown & {
  /** True when the lattice of the part is shown (a part with no lattice draws none). */
  lattice(part: string): boolean;
  outlines(part: string): boolean;
  hinges(part: string): boolean;
  /** True when the mark of the thing `key` has the look of the selection. */
  chosen(key: string): boolean;
  faint: boolean;
  /** The grid and the axis lines: the layer `grid`. */
  grid: boolean;
  /** The calm-water plane of a live pose (view/water.ts): the layer `water`. It shows only
   *  while the view draws a pose. */
  water: boolean;
  /** False for a thing (a key of `craft.things`) that an eye that is off hides, or that is not
   *  of the file of the tab: it is not shown, also when it is selected. */
  allowed(thing: string): boolean;
};

/** What a selected group shows (panels/tree.ts): `mesh`, the lattice of each part (the group
 *  Mesh or a gate); `mass`, each mark of the mass (the group Mass). `noMesh`: the mesh of the
 *  picture shown failed (`meshFailed`): no lattice shows, whatever the rest says. */
export type Shows = { mesh?: boolean; mass?: boolean; noMesh?: boolean };

/** True when `solve` is of the picture `picture` (the picture of the craft shown, or later)
 *  and its mesh failed (also a mesh that the person stopped). */
export function meshFailed(
  solve: SolveMessage | null,
  picture: number | null,
): boolean {
  return (
    solve !== null &&
    picture !== null &&
    solve.picture >= picture &&
    solve.mesh.state === "failed"
  );
}

/**
 * What the view shows: a loft, a lattice, the section outlines and the hinge lines of a part,
 * a group of a reference. The layers and the isolation decide. A part or a reference in
 * `selected` is shown whatever the isolation, the layers of all parts and the layer of the
 * reference say, but its own layers apply (design 8): the own loft value of a selected part
 * and each CAD group switch of a selected reference. (The parts on a selected frame are not
 * selected: only the selected part itself.) `shows.mesh`: the lattice of each part shows,
 * whatever its layer says. The mass marks and `faint`: the rules at the top of this file.
 */
export function shownOf(
  scene: CraftScene | null,
  layers: Layers,
  shows: Shows = {},
  selected: readonly string[] = [],
): ShownLayers {
  const only = isolation(scene, layers.isolated);
  const parts = new Set(selected);
  const references = marked(scene, selected).references;
  const mesh = shows.mesh === true;
  const items = itemsOf(scene);
  const marks = marksOf(scene);
  const massLayer = layers.visibleOf("mass");
  const noLoft = (thing: string) => items.has(thing);
  const hidden = layers.hidden();
  const tab = layers.only === null ? null : new Set(layers.only);
  const allowed = (thing: string) =>
    !hidden.has(thing) && (tab === null || tab.has(thing));
  /** The isolation does not hide a selected part; an eye and the tab do. */
  const inView = (part: string) =>
    allowed(part) && (parts.has(part) || only === null || only.parts.has(part));
  return {
    loft: (part) =>
      inView(part) &&
      (parts.has(part)
        ? (layers.ofPart(part).loft ?? true)
        : layers.visibleOf("loft", part)),
    lattice: (part) =>
      shows.noMesh !== true &&
      inView(part) &&
      (mesh || layers.visibleOf("lattice", part)),
    outlines: (part) => inView(part) && layers.visibleOf("outlines", part),
    hinges: (part) => inView(part) && layers.visibleOf("hinges", part),
    group: (reference, group) =>
      allowed(`references.${reference}`) &&
      (references.has(reference) ||
        ((only === null || only.references.has(reference)) &&
          layers.referenceVisible(reference))) &&
      layers.groupVisible(reference, group),
    mass: (key) =>
      tab === null &&
      marks.has(key) &&
      (massLayer ||
        parts.has(key) ||
        (shows.mass === true && marks.get(key) === "mass")),
    chosen: (key) => marks.has(key) && parts.has(key),
    faint:
      shows.mass === true || (selected.length > 0 && selected.every(noLoft)),
    grid: layers.visibleOf("grid"),
    water: layers.visibleOf("water"),
    allowed,
  };
}

/** The parts that have the outline of the selection: each part that `selected` marks (sets.ts,
 *  `marked`), that is in `drawn` and whose loft `shown` shows. */
export function outlinedOf(
  scene: CraftScene | null,
  shown: Shown,
  selected: readonly string[],
  drawn: Iterable<string>,
): Set<string> {
  const have = new Set(drawn);
  return new Set(
    [...marked(scene, selected).parts].filter(
      (name) => have.has(name) && shown.loft(name),
    ),
  );
}

/** Set the visible flags, the colours, the faint lofts and the chosen marks of the drawn
 *  objects by `shownOf`.
 *  True when something changed (the page then draws one frame). */
export function applyShown(
  view: Pick<CraftView, "parts" | "references">,
  marks: SceneMarks,
  mass: Pick<MassMarks, "objects" | "choose">,
  grid: Pick<GridAxes, "group">,
  scene: CraftScene | null,
  layers: Layers,
  selected: readonly string[],
  shows: Shows = {},
): boolean {
  let changed = false;
  const set = (object: { visible: boolean }, visible: boolean) => {
    if (object.visible === visible) return;
    object.visible = visible;
    changed = true;
  };
  const only = isolation(scene, layers.isolated);
  const shown = shownOf(scene, layers, shows, selected);
  const mark = marked(scene, selected);
  const dimOthers = mark.parts.size + mark.plain.size > 0;
  set(grid.group, shown.grid);
  for (const [name, objects] of view.parts) {
    const loft = shown.loft(name);
    set(objects.loft, loft);
    // a part with no lattice (a pod), or whose lattice has not come, has nothing to show
    const lattice = objects.lattice;
    if (lattice !== null) {
      set(lattice, lattice.geometry.instanceCount > 0 && shown.lattice(name));
      const lines = lattice.material;
      const own = (lines.userData.colour ??= lines.color.getHex());
      const ink = new Color(own);
      if (loft) ink.multiplyScalar(LATTICE_INK);
      if (!lines.color.equals(ink)) {
        lines.color.copy(ink);
        changed = true;
      }
    }
    const outlines = objects.outlines.geometry.instanceCount > 0;
    set(objects.outlines, outlines && shown.outlines(name));
    const material = objects.loft.material;
    const base = (objects.loft.userData.colour ??= material.color.getHex());
    const picked = mark.parts.has(name) || mark.plain.has(name);
    const colour = new Color(base);
    if (dimOthers && !picked) colour.multiplyScalar(DIM);
    if (!material.color.equals(colour)) {
      material.color.copy(colour);
      changed = true;
    }
    if (material.transparent !== shown.faint) {
      // only a faint loft is in the transparent list: the other lofts are drawn as before
      material.transparent = shown.faint;
      material.opacity = shown.faint ? FAINT_OPACITY : 1;
      material.depthWrite = !shown.faint;
      material.needsUpdate = true;
      changed = true;
    }
    // the outlines of a faint loft are faint too: a lighter ink
    const stations = objects.outlines.material;
    const dark: Color = (stations.userData.ink ??= stations.color.clone());
    const line = dark.clone();
    if (shown.faint) line.lerp(WHITE, 1 - FAINT_OUTLINE);
    if (!stations.color.equals(line)) {
      stations.color.copy(line);
      changed = true;
    }
  }
  for (const [key, group] of mass.objects) {
    set(group, shown.mass(key));
    if (mass.choose(key, shown.chosen(key))) changed = true;
  }
  for (const [name, lines] of marks.hinges) set(lines, shown.hinges(name));
  for (const [name, lines] of marks.flaps) {
    const foil = scene?.parts.find((p) => p.flaps.some((f) => f.name === name));
    set(lines, mark.flaps.has(name) && shown.allowed(foil?.name ?? name));
  }
  for (const [name, group] of marks.frames) {
    const on = only === null || only.frames.has(name);
    set(
      group,
      shown.allowed(thingOfFrame(scene, name) ?? name) &&
        (mark.frames.has(name) || (on && layers.visibleOf("frames"))),
    );
  }
  for (const [name, meshes] of view.references) {
    const picked = mark.references.has(name);
    for (const [group, groupMesh] of meshes) {
      set(groupMesh, shown.group(name, group));
      const ghost = groupMesh.material[groupMesh.userData.group as number];
      if (ghost && paint(ghost, picked)) changed = true;
    }
  }
  return changed;
}

/** The colour of a ghost material: its own, or that of a selected reference. True when it
 *  changed. */
function paint(material: MeshBasicNodeMaterial, picked: boolean): boolean {
  const base = (material.userData.colour ??= material.color.getHex());
  const colour = new Color(picked ? SELECTED_REFERENCE : base);
  const opacity = picked ? SELECTED_OPACITY : GHOST_OPACITY;
  if (material.color.equals(colour) && material.opacity === opacity)
    return false;
  material.color.copy(colour);
  material.opacity = opacity;
  return true;
}
