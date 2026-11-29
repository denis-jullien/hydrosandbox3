// What the view shows: the layer state, the isolation and the selection applied to the drawn
// objects. The layer state is the one owner of each `visible` flag (a LineBatch.set shows its
// lines again): the page calls `applyShown` after each sync of the view and after each change
// of the layers or of the selection. `shownOf` is the rule of what the layers and the
// isolation show: the visible flags and the pick (pick.ts) use it. The selection adds to it
// (page redesign 8): a selected part or reference is drawn whatever the layers and the
// isolation say, and `mesh` (Mesh or a gate is selected) shows the lattice of each part. The
// pick does not take the selection: a selected thing that only the selection draws is not
// picked.
//
// The selection (sets.ts, `marked`): the main mark of a marked part is its outline
// (outline.ts). The other parts are also drawn a little darker, only when a part is marked (a
// part, a frame with the parts that it carries, a servo of a frame). A marked frame shows its
// mark also when the frames layer is off. A marked reference is drawn in SELECTED_REFERENCE,
// more opaque; no part is dimmed for it. The panel of the selected thing says `selected` with
// the name: the colour is not the only signal.
import { Color, type MeshBasicNodeMaterial } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import type { CraftView } from "./craft.ts";
import type { SceneMarks } from "./marks.ts";
import type { Shown } from "./pick.ts";
import { GHOST_OPACITY } from "./references.ts";
import { isolation, marked } from "./sets.ts";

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

/** What the layers show: `Shown` (the pick reads it) and the lattice of a part. */
export type ShownLayers = Shown & {
  /** True when the lattice of the part is shown (a part with no lattice draws none). */
  lattice(part: string): boolean;
};

/** What the view shows: a loft and a lattice of a part, a group of a reference (the layers
 *  and the isolation). `mesh`: the lattice of each part shows, whatever its layer says. */
export function shownOf(
  scene: SceneMessage | null,
  layers: Layers,
  mesh = false,
): ShownLayers {
  const only = isolation(scene, layers.isolated);
  return {
    loft: (part) =>
      (only === null || only.parts.has(part)) && layers.visibleOf("loft", part),
    lattice: (part) =>
      (only === null || only.parts.has(part)) &&
      (mesh || layers.visibleOf("lattice", part)),
    group: (reference, group) =>
      (only === null || only.references.has(reference)) &&
      layers.referenceVisible(reference) &&
      layers.groupVisible(reference, group),
  };
}

/** Set the visible flags and the colours of the drawn objects. True when something changed
 *  (the page then draws one frame). A part or a reference in `selected` is drawn whatever
 *  the layers and the isolation say; `mesh` shows the lattice of each part (`shownOf`). */
export function applyShown(
  view: Pick<CraftView, "parts" | "references">,
  marks: SceneMarks,
  scene: SceneMessage | null,
  layers: Layers,
  selected: readonly string[],
  mesh = false,
): boolean {
  let changed = false;
  const set = (object: { visible: boolean }, visible: boolean) => {
    if (object.visible === visible) return;
    object.visible = visible;
    changed = true;
  };
  const only = isolation(scene, layers.isolated);
  const shown = shownOf(scene, layers, mesh);
  const mark = marked(scene, selected);
  // the selected parts themselves, not the parts on a selected frame
  const chosen = new Set(selected);
  const dimOthers = mark.parts.size > 0;
  for (const [name, objects] of view.parts) {
    const on = only === null || only.parts.has(name);
    const loft = shown.loft(name) || chosen.has(name);
    set(objects.loft, loft);
    // a part with no lattice (a pod) has no segment: it stays hidden
    const lattice = objects.lattice.geometry.instanceCount > 0;
    set(objects.lattice, lattice && shown.lattice(name));
    const lines = objects.lattice.material;
    const own = (lines.userData.colour ??= lines.color.getHex());
    const ink = new Color(own);
    if (loft) ink.multiplyScalar(LATTICE_INK);
    if (!lines.color.equals(ink)) {
      lines.color.copy(ink);
      changed = true;
    }
    const outlines = objects.outlines.geometry.instanceCount > 0;
    set(objects.outlines, on && outlines && layers.visibleOf("outlines", name));
    const material = objects.loft.material;
    const base = (objects.loft.userData.colour ??= material.color.getHex());
    const picked = mark.parts.has(name);
    const colour = new Color(base);
    if (dimOthers && !picked) colour.multiplyScalar(DIM);
    if (!material.color.equals(colour)) {
      material.color.copy(colour);
      changed = true;
    }
  }
  for (const [name, lines] of marks.hinges) {
    const on = only === null || only.parts.has(name);
    set(lines, on && layers.visibleOf("hinges", name));
  }
  for (const [name, group] of marks.frames) {
    const on = only === null || only.frames.has(name);
    set(group, mark.frames.has(name) || (on && layers.visibleOf("frames")));
  }
  for (const [name, meshes] of view.references) {
    const picked = mark.references.has(name);
    for (const [group, groupMesh] of meshes) {
      set(groupMesh, picked || shown.group(name, group));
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
