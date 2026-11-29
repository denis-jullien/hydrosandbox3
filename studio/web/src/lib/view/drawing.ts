// The drawn view of the page: the stage, the drawn craft, the marks of the scene, the axes
// marker and the orbit controls, with the rules of the camera. `update` makes the objects equal
// to the session, applies the layers and the selection, and runs the first view of the session
// (first_view.ts): the three-quarter view, fitted to all that is drawn, again for each new part
// or reference, until the person moves the camera or the session is settled with its parts
// complete. Each fit uses the free area of the window that the page gives.
import { Box3 } from "three/webgpu";
import type { Session } from "#lib/link/session.svelte.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import { AxesMarker } from "./axes.ts";
import { boxOfThings, shownBox } from "./boxes.ts";
import {
  fit,
  preset,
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
import { applyShown } from "./show.ts";
import type { Stage } from "./stage.ts";
import { cssValue, partColours } from "./start.ts";

export class Drawing {
  readonly craft: CraftView;
  readonly marks: SceneMarks;
  readonly marker = new AxesMarker();
  private readonly controls: Controls;
  private first = FIRST_VIEW;
  private drawnParts = new Set<string>();
  private drawnReferences = new Set<string>();

  /** `free`: the free area of the window now; `onview`: each new view state. */
  constructor(
    readonly stage: Stage,
    canvas: HTMLCanvasElement,
    private readonly free: () => Rect,
    onview: (view: ViewState) => void,
  ) {
    this.craft = new CraftView(partColours(), cssValue("--reference-colour"));
    this.marks = new SceneMarks(
      cssValue("--frame-colour"),
      cssValue("--hinge-colour"),
    );
    stage.add(this.craft.group);
    stage.add(this.marks.group);
    this.controls = new Controls(stage, canvas, () => this.person());
    document.body.append(this.marker.element);
    this.marker.update(stage.view);
    // the pivot marks have one size on the screen: scaled for the view of each frame
    stage.beforeDraw(() => this.marks.scalePivots(stage.view, stage.size));
    stage.watchView((view) => {
      this.marker.update(view);
      onview(view);
    });
  }

  /** Make the view equal to the session, the layers and the selection; one frame for each
   *  change. */
  update(session: Session, layers: Layers, selected: readonly string[]): void {
    const { stage, craft, marks } = this;
    let changed = craft.sync(session.scene, session.parts, session.references);
    changed = marks.sync(session.scene) || changed;
    changed =
      applyShown(craft, marks, session.scene, layers, selected) || changed;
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
  }

  /** The person moved the camera: the first view ends. */
  person(): void {
    this.first = firstView(this.first, { type: "person" }).state;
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

  /** Fit to `things`: a part, a reference, the pivot of a frame. Nothing else to fit: no move. */
  fitThings(things: readonly string[], session: Session): void {
    this.stage.scene.updateMatrixWorld();
    const box = boxOfThings(things, this.craft, session.scene, this.stage.root);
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
    this.stage.dispose(); // the stage forgets its watchers and disposes its renderer
  }
}
