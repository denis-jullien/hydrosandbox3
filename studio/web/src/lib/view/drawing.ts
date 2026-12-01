// The drawn view of the page: the stage, the drawn craft, the marks of the scene, the mass
// marks, the grid and the axis lines, the outline of the selection, the view cube with the body
// axes under it and the orbit controls, with the rules of the camera.
// The view draws the scene of the active tab (tab_scene.ts): the craft, or the copy as written
// of a piece in the axes of the piece. The root of the stage has the axes of the tab. The
// objects in body axes (the arrays of the parts, the hinge lines, the references, the outline)
// are in one group, `arrays`, that `placeArrays` moves by minus the offset of the tab; the
// marks of the frames and of the mass, and the grid, are in the axes of the tab.
// The grid takes its size from `gridSize` (grid.ts): the size of what the tab draws, or no size
// (the step 0.1 m) with no scene or no loft yet. The mass marks take the size of the whole craft
// (mass_marks.ts, `craftSize`): a ball has the same size in each tab.
// `update` makes the objects equal to the session, applies the layers and the selection, and
// runs the first view of the session (first_view.ts): the three-quarter view, fitted to all
// that is drawn, again for each new part or reference, until the person moves the camera or the
// session is settled with its parts complete. Each fit uses the free area of the window that
// the page gives, less the view cube and the body axes (its largest part out of them): a fit
// does not put the craft under them, and a view button puts the target at the centre of the
// same area.
// `pick` gives the nearest shown thing at a place of the window (pick.ts).
// `labels` gives the numbers beside the mass marks and their places (mass_labels.ts).
import { Box3, Group, Vector3 } from "three/webgpu";
import type { SceneMessage } from "#lib/link/protocol.ts";
import type { PartData, Session } from "#lib/link/session.svelte.ts";
import type { Layers } from "#lib/state/layers.svelte.ts";
import type { Removed } from "#lib/state/pointed.svelte.ts";
import { boxOfThings, pointsOfThings, shownBox, shownPoints } from "./boxes.ts";
import {
  fit,
  metresPerPixel,
  preset,
  project,
  targetAtCentre,
  withCamera,
  type PresetName,
  type Rect,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { Controls } from "./controls.ts";
import { CraftView } from "./craft.ts";
import { ViewCube } from "./cube.ts";
import {
  added,
  FIRST_VIEW,
  firstView,
  keptView,
  partsComplete,
  settled,
  type FirstViewEvent,
} from "./first_view.ts";
import { GridAxes, gridSize } from "./grid.ts";
import { RING_SIGNS } from "./gyration.ts";
import { SceneMarks } from "./marks.ts";
import { labelTexts, type MarkLabel } from "./mass_labels.ts";
import { craftSize, MassMarks, type Anchor } from "./mass_marks.ts";
import { SelectionOutline } from "./outline.ts";
import { nearest, type Hit, type PickMode } from "./pick.ts";
import { applyShown, outlinedOf, shownOf, type Shows } from "./show.ts";
import type { Stage } from "./stage.ts";
import { cssValue, partColours } from "./start.ts";
import {
  axesOfTab,
  placeArrays,
  referencesOfTab,
  type TabScene,
} from "./tab_scene.ts";

export class Drawing {
  readonly craft: CraftView;
  readonly marks: SceneMarks;
  readonly mass: MassMarks;
  readonly outline: SelectionOutline;
  readonly grid: GridAxes;
  readonly cube: ViewCube;
  /** The group of the objects in body axes: the parts and the references, the hinge lines and
   *  the outline of the selection (tab_scene.ts, `placeArrays`). */
  readonly arrays = new Group();
  private readonly controls: Controls;
  /** The size of the craft for the mass marks, kept for its scene and its part data. */
  private sized: {
    scene: SceneMessage | null;
    data: (PartData | undefined)[];
    size: number;
  } = { scene: null, data: [], size: NaN };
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
    this.mass = new MassMarks({
      mass: cssValue("--mass-colour"),
      light: cssValue("--mass-light"),
      pointMass: cssValue("--point-mass-colour"),
      rings: [
        cssValue(RING_SIGNS[0].token),
        cssValue(RING_SIGNS[1].token),
        cssValue(RING_SIGNS[2].token),
      ],
      device: cssValue("--device-colour"),
      selection: cssValue("--selection-colour"),
    });
    this.outline = new SelectionOutline(
      cssValue("--selection-colour"),
      cssValue("--selection-casing"),
    );
    const axes = {
      x: cssValue("--axis-x"),
      y: cssValue("--axis-y"),
      z: cssValue("--axis-z"),
    };
    this.grid = new GridAxes({
      line: cssValue("--grid-line"),
      minorAlpha: parseFloat(cssValue("--grid-minor-alpha")),
      majorAlpha: parseFloat(cssValue("--grid-major-alpha")),
      axes,
    });
    this.arrays.name = "arrays";
    this.arrays.add(this.craft.group, this.marks.hingeGroup);
    stage.add(this.grid.group);
    stage.add(this.arrays);
    stage.add(this.marks.group);
    stage.add(this.mass.group);
    this.arrays.add(this.outline.group);
    this.controls = new Controls(stage, canvas, () => this.person());
    this.cube = new ViewCube(
      stage,
      free,
      {
        face: cssValue("--panel-background"),
        text: cssValue("--panel-text"),
        hoverFace: cssValue("--chosen-background"),
        hoverText: cssValue("--accent"),
        edge: cssValue("--panel-border"),
        hoverEdge: cssValue("--accent"),
        font: cssValue("--font"),
        axes,
      },
      () => this.person(),
    );
    // the pivot marks have one size on the screen: scaled for the view of each frame
    stage.beforeDraw(() => this.marks.scalePivots(stage.view, stage.size));
    // the discs of the centre of gravity turn to the camera; they and the pucks of the radars
    // have one size on the screen
    stage.beforeDraw(() => this.mass.faceCamera(stage.camera));
    stage.beforeDraw(() => this.mass.scaleToScreen(stage.view, stage.size));
    // the silhouettes of the selected parts are made for the view of each frame
    stage.beforeDraw(() => this.outline.update(stage.view, this.arrays.matrix));
    stage.watchView(onview);
  }

  /** Make the view equal to the session, the active tab (`tab`: its `use`, null for the craft
   *  tab, and its scene, tab_scene.ts, null with none), the layers and the selection; one frame
   *  for each change. `shows`: what a selected group shows (show.ts). The result names the
   *  parts and references that went or were made again. */
  update(
    session: Session,
    tab: { use: string | null; scene: TabScene | null },
    layers: Layers,
    selected: readonly string[],
    shows: Shows = {},
  ): Removed {
    const { stage, craft, marks, mass } = this;
    const { use, scene } = tab;
    const references = referencesOfTab(use, scene, session.references);
    let changed = placeArrays(this.arrays, scene);
    changed = craft.sync(scene, session.parts, references) || changed;
    changed = marks.sync(scene) || changed;
    changed = mass.sync(scene, this.marksSize(session)) || changed;
    // made again before the layers apply: the layer owns the visible flag of its group
    const size = gridSize(craft.parts, scene, this.arrays.matrix);
    changed = this.grid.sync(size) || changed;
    // the words of the axes come from the tab: a piece tab with no scene has them too
    this.cube.setAxes(axesOfTab(use));
    changed =
      applyShown(
        craft,
        marks,
        mass,
        this.grid,
        scene,
        layers,
        selected,
        shows,
      ) || changed;
    const shown = shownOf(scene, layers, shows, selected);
    const outlined = outlinedOf(scene, shown, selected, craft.parts.keys());
    changed = this.outline.set(outlined, craft.parts) || changed;
    const events: FirstViewEvent[] = [];
    if (scene) events.push({ type: "scene", generation: scene.generation });
    if (added(this.drawnParts, craft.parts.keys()))
      events.push({ type: "part" });
    if (added(this.drawnReferences, craft.references.keys()))
      events.push({ type: "reference" });
    this.drawnParts = new Set(craft.parts.keys());
    this.drawnReferences = new Set(craft.references.keys());
    const things = Object.keys(session.craft?.things ?? {});
    if (settled(session.jobs, things, session.references.keys())) {
      const sceneParts = (scene?.parts ?? []).map((part) => part.name);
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

  /** The shown thing at (x, y), CSS pixels of the window, or null (pick.ts), with its point in
   *  the axes of the tab. `scene`: the scene of the active tab; `selected`: the selected
   *  things, which are shown whatever the layers say; `shows`: what a selected group shows
   *  (show.ts, `shownOf`). */
  pick(
    x: number,
    y: number,
    scene: TabScene | null,
    layers: Layers,
    selected: readonly string[],
    shows: Shows = {},
    mode: PickMode = "click",
  ): Hit | null {
    const ray = this.stage.rayAt(x, y);
    const shown = shownOf(scene, layers, shows, selected);
    const { parts, references } = this.craft;
    const { view, size } = this.stage;
    const hit = nearest(ray, parts, references, shown, mode, {
      picks: this.mass.picks,
      pixel_m: (p) => metresPerPixel([p.x, p.y, p.z], view, size),
    });
    // a mark gives a point in the axes of the tab; a part and a reference give a point in body
    // axes: the matrix of the group of the arrays takes it into the axes of the tab
    if (hit === null || hit.kind === "mark") return hit;
    const p = new Vector3(...hit.point).applyMatrix4(this.arrays.matrix);
    return { ...hit, point: [p.x, p.y, p.z] };
  }

  /** The numbers beside the mass marks that show now (mass_labels.ts, `labelTexts`), each with
   *  the place of its mark in CSS pixels of the window, the room that the mark takes there,
   *  and the rectangles of the other marks of its thing. A mark at or behind the camera plane
   *  has no label. */
  labels(
    scene: TabScene | null,
    layers: Layers,
    selected: readonly string[],
    shows: Shows = {},
  ): MarkLabel[] {
    const labels: MarkLabel[] = [];
    if (!this.mass.anyShown) return labels; // the usual case: nothing more for a frame
    const s = this.stage;
    const shown = shownOf(scene, layers, shows, selected);
    /** The place of an anchor on the screen and its room in pixels; null behind the camera. */
    const onScreen = ({ point, clear }: Anchor) => {
      const metres = metresPerPixel(
        [point.x, point.y, point.z],
        s.view,
        s.size,
      );
      if (metres <= 0) return null;
      const at = s.toScreen(s.root.worldToLocal(point.clone()));
      return { ...at, clear: clear.m / metres + clear.px };
    };
    for (const [key, text] of labelTexts(scene, shown, selected)) {
      const anchor = this.mass.anchorOf(key);
      const at = anchor && onScreen(anchor);
      if (!anchor || !at) continue;
      const avoid = anchor.others.flatMap((other) => {
        const o = onScreen(other);
        if (o === null) return [];
        return [
          {
            x: o.x - o.clear,
            y: o.y - o.clear,
            w: 2 * o.clear,
            h: 2 * o.clear,
          },
        ];
      });
      labels.push({ key, text, ...at, avoid });
    }
    return labels;
  }

  /** The place in CSS pixels of the window of the centre of the box of a shown part, or null
   *  when `thing` is not a drawn part with its loft shown. */
  screenOf(thing: string): { x: number; y: number } | null {
    const part = this.craft.parts.get(thing);
    if (part === undefined || !part.loft.visible) return null;
    const s = this.stage;
    s.scene.updateMatrixWorld();
    const centre = boxOfThings([thing], this.craft, null, s.root).getCenter(
      new Vector3(),
    );
    const rect = this.canvas.getBoundingClientRect();
    const at = project([centre.x, centre.y, centre.z], s.view, s.size);
    return { x: rect.left + at.x, y: rect.top + at.y };
  }

  /** The rectangle in CSS pixels of the window of the eight corners of the box of a shown part
   *  (a test hook), or null. */
  screenBoxOf(thing: string): Rect | null {
    const part = this.craft.parts.get(thing);
    if (part === undefined || !part.loft.visible) return null;
    const s = this.stage;
    s.scene.updateMatrixWorld();
    const box = boxOfThings([thing], this.craft, null, s.root);
    const rect = this.canvas.getBoundingClientRect();
    const xs: number[] = [];
    const ys: number[] = [];
    for (const x of [box.min.x, box.max.x])
      for (const y of [box.min.y, box.max.y])
        for (const z of [box.min.z, box.max.z]) {
          const at = project([x, y, z], s.view, s.size);
          xs.push(rect.left + at.x);
          ys.push(rect.top + at.y);
        }
    const [x, y] = [Math.min(...xs), Math.min(...ys)];
    return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  }

  /** The place in CSS pixels of the window of the mark of the thing `key` (a test hook), or
   *  null when it has none. */
  markOf(key: string): { x: number; y: number } | null {
    const anchor = this.mass.anchorOf(key);
    if (anchor === null) return null;
    const s = this.stage;
    return s.toScreen(s.root.worldToLocal(anchor.point.clone()));
  }

  /** An act of the person (the camera, a selection, the text): the first view ends, when it
   *  started (first_view.ts). */
  person(): void {
    this.first = firstView(this.first, { type: "person" }).state;
  }

  /** The view to keep for the tab that is left (state/tabs.svelte.ts): the view of the stage,
   *  or null while the first view is open (first_view.ts). A tab left before its first fit
   *  ended gets its first view again when it is entered. */
  viewOfTab(): ViewState | null {
    return keptView(this.first, this.stage.view);
  }

  /** Another tab of the page is entered (state/tabs.svelte.ts): its view, or null for a tab
   *  that had no view yet. Null starts the first view again (first_view.ts): the next `update`
   *  fits all that is drawn, as at the first scene of the session. A kept view ends it. */
  enter(view: ViewState | null): void {
    if (view !== null) {
      this.first = { ...this.first, phase: "ended" };
      this.stage.setView(view);
      return;
    }
    this.first = FIRST_VIEW;
    this.drawnParts = new Set();
    this.drawnReferences = new Set();
  }

  /** The rectangles that the cards cover changed (the text card, the key F9): a fit while the first view
   *  is open (first_view.ts). */
  covers(): void {
    const step = firstView(this.first, { type: "covers" });
    this.first = step.state;
    if (step.fit) this.fitAll(preset("three_quarter", this.stage.view));
  }

  /** Show `held` (a box and points in view axes; with none, all that is shown, the mass marks
   *  too: boxes.ts) in `free`, seen as in `from`. The default `free` is the free area out of
   *  the view cube and the body axes. */
  fitAll(
    from: ViewState = this.stage.view,
    free: Rect = this.fitArea(),
    held?: { box: Box3; points: Vec3[] },
  ): void {
    const s = this.stage;
    s.scene.updateMatrixWorld();
    const { box, points } = held ?? {
      box: shownBox(this.craft), // view axes: the root is turned
      points: shownPoints(this.mass),
    };
    s.setView(fit(box, from, s.size, free, points));
  }

  /** Fit to `things`: a part, a reference, the pivot of a frame, a mass mark, the discs of a
   *  shaft. Nothing else to fit: no move. */
  fitThings(things: readonly string[], scene: TabScene | null): void {
    this.stage.scene.updateMatrixWorld();
    const box = boxOfThings(things, this.craft, scene, this.stage.root);
    const points = pointsOfThings(things, this.mass, scene);
    if (!box.isEmpty() || points.length > 0)
      this.fitAll(this.stage.view, this.fitArea(), { box, points });
  }

  /** The size of the whole craft for the mass marks (mass_marks.ts, `craftSize`), made again
   *  only for a new scene or new part data. */
  private marksSize(session: Session): number {
    const { scene, parts } = session;
    const data = (scene?.parts ?? []).map((part) => parts.get(part.name));
    const kept = this.sized;
    if (
      scene === kept.scene &&
      data.length === kept.data.length &&
      data.every((d, k) => d === kept.data[k])
    )
      return kept.size;
    const size = craftSize(scene, parts);
    this.sized = { scene, data, size };
    return size;
  }

  /** The free area of a fit: the free area out of the view cube (cube.ts, `fitAreaOf`). */
  private fitArea(): Rect {
    return this.cube.fitArea();
  }

  /** A preset keeps the target; the target goes to the centre of the fit area, as for a fit. */
  preset(name: PresetName): void {
    const s = this.stage;
    const targetAt = targetAtCentre(this.fitArea(), s.size);
    s.setView({ ...preset(name, s.view), targetAt });
  }

  camera(ortho: boolean): void {
    this.stage.setView(withCamera(this.stage.view, ortho));
  }

  dispose(): void {
    this.cube.dispose();
    this.controls.dispose();
    this.craft.dispose();
    this.marks.dispose();
    this.mass.dispose();
    this.outline.dispose();
    this.grid.dispose();
    this.stage.dispose(); // the stage forgets its watchers and disposes its renderer
  }
}
