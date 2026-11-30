// The drawn view of the page: the stage, the drawn craft, the marks of the scene, the mass
// marks, the outline of the selection, the axes marker and the orbit controls, with the rules
// of the camera.
// `update` makes the objects equal to the session, applies the layers and the selection, and
// runs the first view of the session (first_view.ts): the three-quarter view, fitted to all
// that is drawn, again for each new part or reference, until the person moves the camera or the
// session is settled with its parts complete. Each fit uses the free area of the window that
// the page gives. `pick` gives the nearest shown thing at a place of the window (pick.ts).
import { Box3, Vector3 } from "three/webgpu";
import type { Session } from "#lib/link/session.svelte.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import type { Removed } from "#lib/state/pointed.svelte.ts";
import { AxesMarker } from "./axes.ts";
import { boxOfThings, shownBox } from "./boxes.ts";
import {
  fit,
  metresPerPixel,
  preset,
  project,
  withCamera,
  type PresetName,
  type Rect,
  type ViewState,
} from "./camera.ts";
import { Controls } from "./controls.ts";
import { CraftView } from "./craft.ts";
import {
  added,
  FIRST_VIEW,
  firstView,
  partsComplete,
  settled,
  type FirstViewEvent,
} from "./first_view.ts";
import { SceneMarks } from "./marks.ts";
import { craftSize, MassMarks } from "./mass_marks.ts";
import { SelectionOutline } from "./outline.ts";
import { nearest, type Hit, type PickMode } from "./pick.ts";
import { applyShown, outlinedOf, shownOf, type Shows } from "./show.ts";
import type { Stage } from "./stage.ts";
import { cssValue, partColours } from "./start.ts";

export class Drawing {
  readonly craft: CraftView;
  readonly marks: SceneMarks;
  readonly mass: MassMarks;
  readonly outline: SelectionOutline;
  readonly marker = new AxesMarker();
  private readonly controls: Controls;
  private first = FIRST_VIEW;
  private drawnParts = new Set<string>();
  private drawnReferences = new Set<string>();

  /** `free`: the free area of the window now; `onview`: each new view state. */
  constructor(
    readonly stage: Stage,
    private readonly canvas: HTMLCanvasElement,
    private readonly free: () => Rect,
    onview: (view: ViewState) => void,
  ) {
    this.craft = new CraftView(partColours(), cssValue("--reference-colour"));
    this.marks = new SceneMarks(
      cssValue("--frame-colour"),
      cssValue("--hinge-colour"),
    );
    this.mass = new MassMarks(cssValue("--frame-colour"));
    this.outline = new SelectionOutline(
      cssValue("--selection-colour"),
      cssValue("--selection-casing"),
    );
    stage.add(this.craft.group);
    stage.add(this.marks.group);
    stage.add(this.mass.group);
    stage.add(this.outline.group);
    this.controls = new Controls(stage, canvas, () => this.person());
    document.body.append(this.marker.element);
    this.marker.update(stage.view);
    // the pivot marks have one size on the screen: scaled for the view of each frame
    stage.beforeDraw(() => this.marks.scalePivots(stage.view, stage.size));
    // the discs of the centre of gravity turn to the camera
    stage.beforeDraw(() => this.mass.faceCamera(stage.camera));
    // the silhouettes of the selected parts are made for the view of each frame
    stage.beforeDraw(() => this.outline.update(stage.view));
    stage.watchView((view) => {
      this.marker.update(view);
      onview(view);
    });
  }

  /** Make the view equal to the session, the layers and the selection; one frame for each
   *  change. `shows`: what a selected group shows (show.ts). The result names the parts and
   *  references that went or were made again. */
  update(
    session: Session,
    layers: Layers,
    selected: readonly string[],
    shows: Shows = {},
  ): Removed {
    const { stage, craft, marks, mass } = this;
    const { scene } = session;
    let changed = craft.sync(scene, session.parts, session.references);
    changed = marks.sync(scene) || changed;
    changed = mass.sync(scene, craftSize(craft.parts, scene)) || changed;
    changed =
      applyShown(craft, marks, mass, scene, layers, selected, shows) || changed;
    const shown = shownOf(session.scene, layers, shows, selected);
    const outlined = outlinedOf(
      session.scene,
      shown,
      selected,
      craft.parts.keys(),
    );
    changed = this.outline.set(outlined, craft.parts) || changed;
    const events: FirstViewEvent[] = [];
    if (session.scene)
      events.push({ type: "scene", generation: session.scene.generation });
    if (added(this.drawnParts, craft.parts.keys()))
      events.push({ type: "part" });
    if (added(this.drawnReferences, craft.references.keys()))
      events.push({ type: "reference" });
    this.drawnParts = new Set(craft.parts.keys());
    this.drawnReferences = new Set(craft.references.keys());
    const things = Object.keys(session.craft?.things ?? {});
    if (settled(session.jobs, things, session.references.keys())) {
      const sceneParts = (session.scene?.parts ?? []).map((part) => part.name);
      events.push({
        type: "settled",
        sceneHasParts: sceneParts.length > 0,
        partsComplete: partsComplete(sceneParts, this.drawnParts, session.jobs),
      });
    }
    let fitNow = false;
    for (const event of events) {
      const step = firstView(this.first, event);
      this.first = step.state;
      fitNow ||= step.fit;
    }
    if (fitNow) this.fitAll(preset("three_quarter", stage.view));
    else if (changed) stage.invalidate();
    return craft.removed;
  }

  /** The shown thing at (x, y), CSS pixels of the window, or null (pick.ts). `selected`:
   *  the selected things, which are shown whatever the layers say; `shows`: what a selected
   *  group shows (show.ts, `shownOf`). */
  pick(
    x: number,
    y: number,
    session: Session,
    layers: Layers,
    selected: readonly string[],
    shows: Shows = {},
    mode: PickMode = "click",
  ): Hit | null {
    const ray = this.stage.rayAt(x, y);
    const shown = shownOf(session.scene, layers, shows, selected);
    const { parts, references } = this.craft;
    const { view, size } = this.stage;
    return nearest(ray, parts, references, shown, mode, {
      picks: this.mass.picks,
      pixel_m: (p) => metresPerPixel([p.x, p.y, p.z], view, size),
    });
  }

  /** The place in CSS pixels of the window of the centre of the box of a shown part, or null
   *  when `thing` is not a drawn part with its loft shown. */
  screenOf(thing: string): { x: number; y: number } | null {
    const part = this.craft.parts.get(thing);
    if (part === undefined || !part.loft.visible) return null;
    const s = this.stage;
    s.scene.updateMatrixWorld();
    const centre = boxOfThings(
      [thing],
      this.craft,
      this.mass,
      null,
      s.root,
    ).getCenter(new Vector3());
    const rect = this.canvas.getBoundingClientRect();
    const at = project([centre.x, centre.y, centre.z], s.view, s.size);
    return { x: rect.left + at.x, y: rect.top + at.y };
  }

  /** An act of the person (the camera, a selection, the text): the first view ends, when it
   *  started (first_view.ts). */
  person(): void {
    this.first = firstView(this.first, { type: "person" }).state;
  }

  /** The rectangles that the cards cover changed (the text card, the key F9): a fit while the first view
   *  is open (first_view.ts). */
  covers(): void {
    const step = firstView(this.first, { type: "covers" });
    this.first = step.state;
    if (step.fit) this.fitAll(preset("three_quarter", this.stage.view));
  }

  /** Show `box` (or all that is shown: boxes.ts) in `free`, seen as in `from`. */
  fitAll(
    from: ViewState = this.stage.view,
    free: Rect = this.free(),
    box?: Box3,
  ): void {
    const s = this.stage;
    s.scene.updateMatrixWorld();
    const shown = box ?? shownBox(this.craft); // view axes: the root is turned
    s.setView(fit(shown, from, s.size, free));
  }

  /** Fit to `things`: a part, a reference, the pivot of a frame, a mass mark, the discs of a
   *  shaft. Nothing else to fit: no move. */
  fitThings(things: readonly string[], session: Session): void {
    this.stage.scene.updateMatrixWorld();
    const box = boxOfThings(
      things,
      this.craft,
      this.mass,
      session.scene,
      this.stage.root,
    );
    if (!box.isEmpty()) this.fitAll(this.stage.view, this.free(), box);
  }

  /** A preset keeps the target; the target goes to the centre of the free area. */
  preset(name: PresetName): void {
    const s = this.stage;
    const free = this.free();
    const { w, h } = s.size;
    const targetAt: [number, number] =
      w > 0 && h > 0
        ? [(free.x + free.w / 2) / w, (free.y + free.h / 2) / h]
        : [0.5, 0.5];
    s.setView({ ...preset(name, s.view), targetAt });
  }

  camera(ortho: boolean): void {
    this.stage.setView(withCamera(this.stage.view, ortho));
  }

  dispose(): void {
    this.controls.dispose();
    this.marker.dispose();
    this.craft.dispose();
    this.marks.dispose();
    this.mass.dispose();
    this.outline.dispose();
    this.stage.dispose(); // the stage forgets its watchers and disposes its renderer
  }
}
