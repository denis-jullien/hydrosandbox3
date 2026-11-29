// What the view shows: the layer state, the isolation and the selection applied to the drawn
// objects. The layer state is the one owner of each `visible` flag (a LineBatch.set shows its
// lines again): the page calls `applyShown` after each sync of the view and after each change
// of the layers or of the selection. `shownOf` is the one rule of what is shown: the visible
// flags and the pick (pick.ts) use it.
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

/** What the view shows: a loft of a part, a group of a reference (the layers and the
 *  isolation). */
export function shownOf(scene: SceneMessage | null, layers: Layers): Shown {
  const only = isolation(scene, layers.isolated);
  return {
    loft: (part) =>
      (only === null || only.parts.has(part)) && layers.visibleOf("loft", part),
    group: (reference, group) =>
      (only === null || only.references.has(reference)) &&
      layers.referenceVisible(reference) &&
      layers.groupVisible(reference, group),
  };
}

/** Set the visible flags and the colours of the drawn objects. True when something changed
 *  (the page then draws one frame). */
export function applyShown(
  view: Pick<CraftView, "parts" | "references">,
  marks: SceneMarks,
  scene: SceneMessage | null,
  layers: Layers,
  selected: readonly string[],
): boolean {
  let changed = false;
  const set = (object: { visible: boolean }, visible: boolean) => {
    if (object.visible === visible) return;
    object.visible = visible;
    changed = true;
  };
  const only = isolation(scene, layers.isolated);
  const shown = shownOf(scene, layers);
  const mark = marked(scene, selected);
  const dimOthers = mark.parts.size > 0;
  for (const [name, objects] of view.parts) {
    const on = only === null || only.parts.has(name);
    set(objects.loft, shown.loft(name));
    // a part with no lattice (a pod) has no segment: it stays hidden
    const lattice = objects.lattice.geometry.instanceCount > 0;
    set(objects.lattice, on && lattice && layers.visibleOf("lattice", name));
    const lines = objects.lattice.material;
    const own = (lines.userData.colour ??= lines.color.getHex());
    const ink = new Color(own);
    if (shown.loft(name)) ink.multiplyScalar(LATTICE_INK);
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
    for (const [group, mesh] of meshes) {
      set(mesh, shown.group(name, group));
      const ghost = mesh.material[mesh.userData.group as number];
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
