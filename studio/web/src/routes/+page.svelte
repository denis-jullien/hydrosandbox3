<script lang="ts">
  // The page of the studio: the link to the server, the tabs of the page and the state of the
  // work of each (state/tabs.svelte.ts, state/work.svelte.ts: the selection, the layers, the
  // tree, the camera), the scene of the craft (view/sets.ts, `craftScene`: the view and the
  // cards read it), the drawn view (view/drawing.ts) with the layers and the selection of the
  // active tab, the shell over it (panels/Workbench.svelte: the header, the ribbon, the cards,
  // the foot line), the numbers beside the mass marks, the texts of the pointer, and the key map
  // (keys.ts). The tab of a source file draws the same objects with its own layers, its own
  // camera and the grid in the axes of the file (view/source_view.ts).
  import { untrack } from "svelte";
  import { Vector3 } from "three/webgpu";
  import { keyHandler } from "#lib/keys.ts";
  import { Link } from "#lib/link/client.ts";
  import type { Row } from "#lib/link/protocol.ts";
  import { Session } from "#lib/link/session.svelte.ts";
  import MarkLabels from "#lib/panels/MarkLabels.svelte";
  import PickLabels from "#lib/panels/PickLabels.svelte";
  import { coveredRects, freeNow } from "#lib/panels/covers.ts";
  import { paramsShown } from "#lib/panels/params.ts";
  import { massShown, meshShown } from "#lib/panels/tree.ts";
  import Workbench from "#lib/panels/Workbench.svelte";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import { Pointed } from "#lib/state/pointed.svelte.ts";
  import { PictureTimes } from "#lib/state/times.ts";
  import { Tabs } from "#lib/state/tabs.svelte.ts";
  import {
    takePictures,
    watchActs,
    type Work,
  } from "#lib/state/work.svelte.ts";
  import {
    START_VIEW,
    type PresetName,
    type Rect,
    type ViewState,
  } from "#lib/view/camera.ts";
  import type { AxisEnd, TriadPlace } from "#lib/view/cube.ts";
  import { Drawing } from "#lib/view/drawing.ts";
  import type { MarkLabel } from "#lib/view/mass_labels.ts";
  import { ViewPointer } from "#lib/view/pointer.ts";
  import { failureText, type Backend } from "#lib/view/renderer.ts";
  import { gridText } from "#lib/view/grid.ts";
  import { drawnOld, drawnPose } from "#lib/view/live_pose.ts";
  import { craftScene, viewedThings } from "#lib/view/sets.ts";
  import { meshFailed, shownOf, type Shows } from "#lib/view/show.ts";
  import { madeSourceOf, sourceStateOf } from "#lib/panels/source.ts";
  import { fileMatrix } from "#lib/view/source_view.ts";
  import type { Frame } from "#lib/view/stage.ts";
  import { startStage } from "#lib/view/start.ts";

  /** What the end-to-end tests read. */
  type Studio = {
    backend: Backend;
    readonly frames: number;
    readonly view: ViewState;
    readonly drawnParts: number;
    /** The final names of the `part` messages whose arrays the view draws (the same arrays:
     *  found by identity). */
    readonly drawnArrays: string[];
    /** The free area of the window now. */
    readonly free: Rect;
    readonly selection: { things: readonly string[]; from: string | null };
    readonly layers: Layers;
    /** The names of the parts whose loft shows, and `references.<name>` for each reference
     *  with a group that shows: what the view draws now. */
    readonly drawn: string[];
    /** The file of the active tab, or null: the craft tab. */
    readonly tab: string | null;
    /** The place in CSS pixels of a point in body axes, as the camera draws it. */
    toScreen(point: [number, number, number]): { x: number; y: number };
    /** The place in CSS pixels of the centre of the box of a shown part, or null. */
    project(thing: string): { x: number; y: number } | null;
    /** The loft point `index` of a drawn part where the view draws it now (the live pose), in
     *  body axes, or null. */
    pointOf(thing: string, index: number): [number, number, number] | null;
    /** True when the view draws the water plane of the live pose now. */
    readonly water: boolean;
    /** The live pose of the last frame that drew a new pose: its epoch, its step, and the
     *  time of the end of that draw (performance.now(), ms); null before the first (a
     *  measure, read only). */
    readonly posed: { epoch: number; step: number; at_ms: number } | null;
    /** The rectangle in CSS pixels of the box of a shown part, or null. */
    screenBox(thing: string): Rect | null;
    /** The place in CSS pixels of the mark of a thing (a ball, a puck), or null. */
    markAt(key: string): { x: number; y: number } | null;
    /** The time of the build of the search tree of each reference, ms (a measure). */
    readonly treeMs: Record<string, number>;
    /** A test hook: fit all in `free` as if panels covered the rest of the window. */
    fitIn(free: Rect): void;
    /** The times of each picture (a measure, read only). */
    readonly times: PictureTimes;
    /** A measure hook: a change of the value of the parameter `name` as the slider of the
     *  parameters card sends it (`session.changes`, with the set in use that the card
     *  shows). It throws when the page has no parameters or a change waits: the wait of a
     *  change that waits would go into the measure. It does less than the card: it does not
     *  round the value to the digits of the slider, and it also sends a value that is the
     *  value now (the card sends nothing then). Give a new value on a step of the slider. */
    setParam(name: string, value: number): void;
    /** What the page holds of the last good picture (a measure, read only): the number of its
     *  scene, the mass of the body, the value of each parameter (of the last load), and the
     *  rows of a thing of the craft (`craft.things`, empty for a key that it does not have). */
    readonly shown: {
      scene: number | null;
      body_mass_kg: number | null;
      params: Record<string, number>;
      rows(key: string): Row[];
    };
    /** The count of the pictures that the page took: a craft and its tree (a test waits for a
     *  new one). */
    readonly crafts: number;
    /** The keys of the things whose mass marks are visible now (view/mass_marks.ts). */
    readonly marks: string[];
    /** What a click at (x, y), CSS pixels of the window, would select now (no change); null
     *  for empty space. */
    pickAt(x: number, y: number): { kind: string; name: string } | null;
    /** The view cube and the body axes under it (view/cube.ts, view/axes.ts): the place of
     *  the cube and the triad in the window, the place of the cube only, the lines of the triad
     *  (window places) and its box, the place of the centre of a face in sight (else null),
     *  and the face of the view now (else null). */
    readonly cube: {
      rect(): Rect;
      cubeRect(): Rect;
      triad(): TriadPlace;
      faceAt(end: AxisEnd): { x: number; y: number } | null;
      atTarget(): AxisEnd | null;
      /** The count of the times that the cube was placed (on the free area). */
      placed(): number;
      /** Show or hide the cube and the triad, as F9 does, with no change of the cards. */
      show(on: boolean): void;
    };
    /** A test hook (view/stage.ts `capture`): the pixels of one frame drawn into a render
     *  target of the size of the canvas, device pixels, with the view cube, read back from the
     *  GPU. Linear colours (no output conversion), the first row at the top. It draws no frame
     *  of the canvas: `frames` does not change. */
    capture(): Promise<Frame>;
    /** The grid (view/grid.ts): the size of what the view draws that its step comes from (null: no
     *  size), the step, the count of its lines and the count of the drawn segments, and the place
     *  in CSS pixels where the three axis lines start. */
    readonly grid: {
      size_m: number | null;
      step_m: number;
      lines: number;
      segments: number;
      axisStart(): { x: number; y: number };
    };
  };

  const session = new Session();
  const tabs = new Tabs();
  /** The work of the active tab. */
  const work = $derived(tabs.work);
  const pointed = new Pointed();
  const times = new PictureTimes();
  let canvas: HTMLCanvasElement;
  let drawing = $state.raw<Drawing | null>(null);
  /** The view state of the stage, for the bar. */
  let view = $state.raw<ViewState>(START_VIEW);
  /** False after F9: the view with the header alone. */
  let cardsShown = $state(true);
  /** True while the list of Quick find is open (Ctrl K, or its button in the header). */
  let findOpen = $state(false);
  /** True while a popover of the shell is open (the layers card, the list of the state chip).
   *  A click on the view then only closes it: no pick, no clear of the selection. (The popover
   *  closes at the `click` event, after the `pointerup` of the pick: it is still open here.) */
  let popoverOpen = $state(false);
  /** The numbers beside the mass marks at the last frame, and the rectangles that they must not
   *  lie on then (the cards, the bars, the area of the view cube and the triad). */
  let markLabels = $state.raw<MarkLabel[]>([]);
  let covered = $state.raw<Rect[]>([]);

  // The link: the websocket of the host of the page.
  $effect(() => {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const link = new Link(`${scheme}//${location.host}/ws`);
    link.onmessage((message) => {
      times.message(message, performance.now());
      // The first frame after `picture` `shape` shows the new shape, and the first frame after
      // a `solve` with the mesh current shows the mesh (the measure of the viewer). The view
      // can draw the new parts and lattices before these messages come, and the messages
      // change nothing in the view: so ask for that frame. A frame that is asked already gives
      // no second frame (view/stage.ts). A `lattice` and a `reference` change the view: its
      // effect asks for their frame.
      if (
        (message.type === "picture" && message.state === "shape") ||
        (message.type === "solve" && message.mesh.state === "current")
      )
        drawing?.stage.invalidate();
    });
    session.connect(link);
    return () => {
      link.close();
      // the timer of the result of a command (live/command.svelte.ts)
      session.command.destroy();
    };
  });

  // The view. A component that is destroyed during the start sets nothing and keeps nothing.
  $effect(() => {
    let made: Drawing | null = null;
    let pointer: ViewPointer | null = null;
    let stopped = false;
    startStage(canvas, () => stopped)
      .then((started) => {
        if (started === null) return;
        if (stopped) {
          started.stage.dispose(); // the stage disposes its renderer
          return;
        }
        const s = started.stage;
        const d = new Drawing(s, canvas, free, (v) => (view = v));
        // the frame mark, then the next animation frame after a frame that set it: a later
        // end of the measure, for the record only (it draws nothing)
        s.afterDraw(() => {
          if (times.frame(performance.now()))
            requestAnimationFrame(() => times.nextFrame(performance.now()));
        });
        s.afterDraw(() => relabel(d)); // the labels follow what is drawn
        // the pose of the last frame that drew a new pose, and the end of that draw (a measure)
        let posed: Studio["posed"] = null;
        s.afterDraw(() => {
          const pose = d.appliedPose?.message;
          if (
            pose !== undefined &&
            (posed === null ||
              posed.epoch !== pose.epoch ||
              posed.step !== pose.step)
          )
            posed = {
              epoch: pose.epoch,
              step: pose.step,
              at_ms: performance.now(),
            };
        });
        pointer = new ViewPointer(canvas, {
          click: (x, y) => {
            if (popoverOpen) return;
            const { layers, selection } = work;
            const hit = d.pick(x, y, scene, layers, viewed, shows);
            pointed.click(hit, selection);
          },
          hover: (x, y) => {
            pointed.hovered(
              d.pick(x, y, scene, work.layers, viewed, shows, "hover"),
              x,
              y,
            );
          },
          leave: () => pointed.hovered(null, 0, 0),
        });
        made = d;
        drawing = d;
        view = s.view;
        session.backend = `Back end: ${started.text}`;
        const studio: Studio = {
          backend: started.backend,
          get frames() {
            return s.frames;
          },
          get view() {
            return s.view;
          },
          get drawnParts() {
            return d.craft.parts.size;
          },
          get drawnArrays() {
            return [...d.craft.parts.values()].flatMap(({ loft }) => {
              const points = loft.geometry.getAttribute("position").array;
              return [...session.parts]
                .filter(([, data]) => data.arrays.loft_points === points)
                .map(([name]) => name);
            });
          },
          get free() {
            return free();
          },
          get selection() {
            const { selection } = work;
            return { things: [...selection.things], from: selection.from };
          },
          get layers() {
            return work.layers;
          },
          get drawn() {
            const { parts, references } = d.craft;
            return [
              ...[...parts]
                .filter(([, objects]) => objects.loft.visible)
                .map(([name]) => name),
              ...[...references]
                .filter(([, meshes]) =>
                  [...meshes.values()].some((mesh) => mesh.visible),
                )
                .map(([name]) => `references.${name}`),
            ];
          },
          get tab() {
            return tabs.active;
          },
          toScreen: (point) => s.toScreen(new Vector3(...point)),
          project: (thing) => d.screenOf(thing),
          pointOf: (thing, index) => d.pointOf(thing, index),
          get water() {
            return d.waterShown;
          },
          get posed() {
            return posed;
          },
          screenBox: (thing) => d.screenBoxOf(thing),
          markAt: (key) => d.markOf(key),
          get treeMs() {
            return Object.fromEntries(d.craft.treeMs);
          },
          fitIn(area: Rect) {
            d.person();
            d.fitAll(s.view, area);
          },
          times,
          setParam(name: string, value: number) {
            if (session.params === null)
              throw new Error("the page has no parameters");
            if (session.changes.waiting)
              throw new Error("a change of a parameter waits for its picture");
            session.changes.change(name, value, session.params.use);
          },
          get shown() {
            const { scene, params, craft } = session;
            return {
              scene: scene?.picture ?? null,
              body_mass_kg: scene?.mass.body.mass_kg ?? null,
              params: Object.fromEntries(
                (params?.parameters ?? []).map((each) => [
                  each.name,
                  each.value,
                ]),
              ),
              rows: (key: string) => craft?.things[key]?.rows ?? [],
            };
          },
          get crafts() {
            return crafts;
          },
          pickAt(x: number, y: number) {
            const hit = d.pick(x, y, scene, work.layers, viewed, shows);
            return hit === null ? null : { kind: hit.kind, name: hit.name };
          },
          get marks() {
            return [...d.mass.objects]
              .filter(([, group]) => group.visible)
              .map(([key]) => key);
          },
          cube: {
            rect: () => d.cube.rect(),
            cubeRect: () => d.cube.cubeRect(),
            triad: () => d.cube.triad(),
            faceAt: (end) => d.cube.faceAt(end),
            atTarget: () => d.cube.atTarget(),
            placed: () => d.cube.placed(),
            show: (on) => d.cube.show(on),
          },
          capture: () => s.capture(() => d.cube.draw()),
          get grid() {
            const g = d.grid;
            const size_m = Number.isFinite(g.size_m) ? g.size_m : null;
            return {
              size_m,
              step_m: g.step_m,
              lines: g.lines,
              segments: g.segments,
              axisStart: () => {
                s.scene.updateMatrixWorld();
                return s.toScreen(s.root.worldToLocal(g.axisStart()));
              },
            };
          },
        };
        (window as { __studio?: Studio }).__studio = studio;
      })
      .catch((error: unknown) => {
        if (!stopped) session.backend = failureText(error);
      });
    return () => {
      stopped = true;
      pointer?.dispose();
      made?.dispose();
      pointed.clear();
      markLabels = [];
      drawing = null;
      delete (window as { __studio?: Studio }).__studio;
    };
  });

  // The layers of each tab follow the references of the session; a new picture keeps the
  // selection, the isolation and the open rows of what it still has, by name (work.svelte.ts),
  // and closes the tab of a file that the craft no longer has (tabs.svelte.ts). (These come
  // before the effect of the view: it reads them.)
  $effect(() => {
    const references = new Map(session.references);
    const works = [tabs.craft, ...tabs.sources.map((tab) => tab.work)];
    untrack(() => {
      for (const each of works) each.layers.takeReferences(references);
    });
  });
  /** The count of the pictures that the page took (`__studio.crafts`). */
  let crafts = 0;
  takePictures(session, tabs, () => (crafts += 1));

  // An act of the person on the selection ends the first view (first_view.ts).
  watchActs(
    () => work.selection,
    () => drawing?.person(),
  );

  // The view cube and the body axes hide with the cards (F9). (This effect comes before the
  // effect of the covers: the fit of the first view after F9 does not keep out from under a
  // hidden cube.)
  $effect(() => {
    if (drawing === null) return;
    drawing.cube.show(cardsShown);
  });

  /** True while the parameters card shows. */
  const paramsOn = $derived(paramsShown(session.params));
  // The parameters card comes, goes or is made small, or F9 hides or shows the cards: the free
  // area changes with no act on the camera or the selection. The first view fits again while it
  // is open (first_view.ts); it does not end.
  // (This effect runs after the cards are in the page or out of it: the fit reads their
  // rectangles.)
  $effect(() => {
    void cardsShown;
    void paramsOn; // a boolean: a new params message alone does not fit again
    void tabs.craft.paramsSmall;
    untrack(() => {
      drawing?.covers();
      if (drawing) relabel(drawing); // a card can cover a label with no new frame
    });
  });

  /** The scene of the craft (view/sets.ts): the view, the pick, the labels, the foot line and
   *  the cards read it at the time of use. */
  const scene = $derived(
    session.scene === null ? null : craftScene(session.scene),
  );
  /** The things that the view marks: the selection, with what a selected actuator moves. */
  const viewed = $derived(viewedThings(session.craft, work.selection.things));
  // Mesh, Checks or a gate is selected: the lattice of each part shows; Mass: each mark of the
  // mass. No lattice while the mesh of the picture shown failed.
  const shows = $derived<Shows>({
    mesh: meshShown(work.selection),
    mass: massShown(work.selection),
    noMesh: meshFailed(session.solve, session.craft?.picture ?? null),
  });
  /** The step of the grid of the view (view/grid.ts), or null before the view starts. */
  let gridStep = $state<number | null>(null);
  // A change of tab: the camera of the tab that is left is kept, and the tab that is entered
  // gets its own camera again; at its first entry the tab of a file fits what it shows (after
  // the view applied its layers: the effect of the view does it). The grid and its axis lines go
  // to the axes of the file of the tab, or back to the body axes.
  /** The work that the view shows now. */
  let viewedWork: Work | null = null;
  /** True when the view must fit what the tab shows after its next update. */
  let fitTab = false;
  $effect(() => {
    const now = work;
    const d = drawing;
    if (d === null) return;
    untrack(() => {
      if (viewedWork === now) return;
      if (viewedWork !== null) viewedWork.view = d.stage.view;
      if (now.view !== null) d.stage.setView(now.view);
      else fitTab = viewedWork !== null;
      viewedWork = now;
    });
  });
  /** The made `source` of the file of the active tab when it is of the craft shown
   *  (`sourceStateOf`, as the panel); else null: the grid stays in body axes. */
  const tabSource = $derived(
    tabs.active === null
      ? null
      : madeSourceOf(
          sourceStateOf(session, session.sources, session.jobs, tabs.active),
        ),
  );
  $effect(() => {
    const matrix = fileMatrix(tabSource);
    if (drawing?.grid.place(matrix)) drawing.stage.invalidate();
  });
  /** The words of the foot line for the grid: null when its layer is off. */
  const gridWords = $derived(
    gridStep !== null && shownOf(scene, work.layers, shows, viewed).grid
      ? gridText(gridStep)
      : null,
  );
  // The view follows the session, the scene, the layers and the selection.
  $effect(() => {
    const { layers } = work;
    const things = viewed;
    const removed = drawing?.update(session, scene, layers, things, shows);
    if (drawing)
      untrack(() => {
        if (drawing && drawing.grid.step_m !== gridStep)
          gridStep = drawing.grid.step_m;
        if (drawing && fitTab) {
          fitTab = false;
          drawing.person();
          drawing.fitAll();
        }
      });
    // the box and the hover of a thing that went or was made again go too; the box of a
    // group that is hidden or isolated away goes
    if (removed) untrack(() => pointed.forget(removed));
    if (drawing)
      untrack(() => pointed.keepShown(shownOf(scene, layers, shows, things)));
  });

  // The live pose (design 8.3 of the live desk, view/live_pose.ts): the newest pose that the
  // view draws by the state of the link (8.2); the view applies it at its next frame.
  $effect(() => {
    const d = drawing;
    const pose = drawnPose(session.live);
    if (d) untrack(() => d.pose(pose));
  });

  /** The place on the screen of the point of the box of a pick on a reference; it follows
   *  the view. */
  const boxAt = $derived.by(() => {
    const box = pointed.box;
    if (box === null || drawing === null) return null;
    void view; // a new view moves the box
    return drawing.stage.toScreen(new Vector3(...box.point));
  });

  /** The numbers beside the mass marks and the rectangles that they must not lie on (the cards,
   *  the bars, and the area of the view cube and the triad while it shows), as they are now. A
   *  new value only for a change (this runs after each frame). */
  function relabel(d: Drawing): void {
    const labels = d.labels(scene, work.layers, viewed, shows);
    const rects = labels.length > 0 ? d.cube.labelCovers(coveredRects()) : [];
    if (JSON.stringify(labels) !== JSON.stringify(markLabels))
      markLabels = labels;
    if (JSON.stringify(rects) !== JSON.stringify(covered)) covered = rects;
  }

  /** The free area of the window now: between the bars and the cards that show. */
  function free(): Rect {
    const size = drawing?.stage.size ?? {
      w: window.innerWidth,
      h: window.innerHeight,
    };
    return freeNow(size);
  }

  /** A button of the view or of the ribbon: an action of the person on the camera. */
  function byPerson(act: (d: Drawing) => void): void {
    if (drawing === null) return;
    drawing.person();
    act(drawing);
  }

  /** The key F9 and the tool `Hide the cards` of Quick find. */
  function toggleCards(): void {
    cardsShown = !cardsShown;
  }

  const onkey = keyHandler({
    toggle_panels: toggleCards,
    quick_find: () => (findOpen = true),
  });
</script>

<svelte:window onkeydown={onkey} />

<!-- an error of the craft file: the last good picture stays, with less colour; an old live
     pose (stale, or held at no tap) has less colour too (8.2, 12.5 of the live desk) -->
<canvas
  bind:this={canvas}
  class="view"
  class:old={session.old || drawnOld(session.live, session.lost)}
></canvas>
<!-- before the shell: the cards are drawn over the labels -->
<MarkLabels labels={markLabels} {covered} />

<Workbench
  {session}
  {tabs}
  {scene}
  ortho={view.ortho}
  {cardsShown}
  grid={gridWords}
  onfit={() => byPerson((d) => d.fitAll())}
  onpreset={(name: PresetName) => byPerson((d) => d.preset(name))}
  oncamera={(ortho) => byPerson((d) => d.camera(ortho))}
  onfitthings={(things) => byPerson((d) => d.fitThings(things, scene))}
  oncards={toggleCards}
  bind:findOpen
  bind:popoverOpen
/>
<PickLabels
  hover={pointed.hover}
  box={pointed.box}
  {boxAt}
  onclose={() => pointed.closeBox()}
/>

<style>
  .view {
    position: fixed;
    inset: 0;
    width: 100vw;
    height: 100vh;
    display: block;
  }
  .view.old {
    filter: saturate(var(--old-saturation));
  }
</style>
