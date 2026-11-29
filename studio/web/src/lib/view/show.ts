// What the view shows: the layer state, the isolation and the selection applied to the drawn
// objects. The layer state is the one owner of each `visible` flag (a LineBatch.set shows its
// lines again): the page calls `applyShown` after each sync of the view and after each change
// of the layers or of the selection.
//
// The selection in this step: the selected parts keep their colour and get a small emissive
// tint; the other parts are drawn darker. The panel of the selected thing says `selected` with
// the name: the colour is not the only signal. Task 9 adds the outline.
import { Color } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import type { CraftView } from "./craft.ts";
import type { SceneMarks } from "./marks.ts";

/** The factor of the colour of a part that is not selected while something is selected. */
export const DIM = 0.45;
/** The emissive colour of a selected part, as a factor of its colour. */
const TINT = 0.25;

/** The parts that an isolation shows: each isolated part and each part that an isolated frame
 *  carries. Null when nothing is isolated. */
export function shownParts(
  scene: SceneMessage | null,
  isolated: readonly string[] | null,
): Set<string> | null {
  if (isolated === null) return null;
  const keys = new Set(isolated);
  const shown = new Set<string>();
  for (const part of scene?.parts ?? []) {
    if (keys.has(part.name) || keys.has(`frames.${part.frame}`))
      shown.add(part.name);
  }
  return shown;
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
  const isolatedParts = shownParts(scene, layers.isolated);
  const isolated = new Set(layers.isolated ?? []);
  const shown = (part: string) =>
    isolatedParts === null || isolatedParts.has(part);
  const anySelected = selected.length > 0;
  for (const [name, objects] of view.parts) {
    const on = shown(name);
    set(objects.loft, on && layers.visibleOf("loft", name));
    // a part with no lattice (a pod) has no segment: it stays hidden
    const lattice = objects.lattice.geometry.instanceCount > 0;
    set(objects.lattice, on && lattice && layers.visibleOf("lattice", name));
    const outlines = objects.outlines.geometry.instanceCount > 0;
    set(objects.outlines, on && outlines && layers.visibleOf("outlines", name));
    const material = objects.loft.material;
    const base = (objects.loft.userData.colour ??= material.color.getHex());
    const picked = selected.includes(name);
    const colour = new Color(base);
    if (anySelected && !picked) colour.multiplyScalar(DIM);
    const emissive = picked
      ? new Color(base).multiplyScalar(TINT)
      : new Color(0);
    if (!material.color.equals(colour) || !material.emissive.equals(emissive)) {
      material.color.copy(colour);
      material.emissive.copy(emissive);
      changed = true;
    }
  }
  for (const [name, lines] of marks.hinges) {
    set(lines, shown(name) && layers.visibleOf("hinges", name));
  }
  for (const lines of marks.frames.values()) {
    set(lines, layers.visibleOf("frames"));
  }
  for (const [name, meshes] of view.references) {
    const on =
      (layers.isolated === null || isolated.has(`references.${name}`)) &&
      layers.referenceVisible(name);
    for (const [group, mesh] of meshes) {
      set(mesh, on && layers.groupVisible(name, group));
    }
  }
  return changed;
}
