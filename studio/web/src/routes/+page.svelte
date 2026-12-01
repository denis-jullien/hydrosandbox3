<script lang="ts">
  // The page of the studio: the link to the server, the tabs (state/tabs.svelte.ts: the state
  // of the work in each tab), the scene of the active tab (view/tab_scene.ts: the one place that
  // decides it; the view and the cards read it), the drawn view (view/drawing.ts) with the
  // layers and the selection of the active tab, the shell over it (panels/Workbench.svelte: the
  // header, the ribbon, the cards, the foot line), the numbers beside the mass marks, the texts
  // of the pointer, and the key map (keys.ts). Each reader takes `tabs.active` and the scene
  // of the tab at the time of use.
  import { untrack } from "svelte";
  import { Vector3 } from "three/webgpu";
  import { keyHandler } from "#lib/keys.ts";
  import { Link } from "#lib/link/client.ts";
  import { Session } from "#lib/link/session.svelte.ts";
  import MarkLabels from "#lib/panels/MarkLabels.svelte";
  import PickLabels from "#lib/panels/PickLabels.svelte";
  import { coveredRects, freeNow } from "#lib/panels/covers.ts";
  import { massShown, meshShown } from "#lib/panels/tree.ts";
  import Workbench from "#lib/panels/Workbench.svelte";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import { Pointed } from "#lib/state/pointed.svelte.ts";
  import { Tabs, watchActs } from "#lib/state/tabs.svelte.ts";
  import { OpenTimes } from "#lib/state/times.ts";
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
  import { shownOf, type Shows } from "#lib/view/show.ts";
  import { axesOfTab, sceneOfTab } from "#lib/view/tab_scene.ts";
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
    /** The mark that the text card shows: the file and the line of the key, or null (also
     *  when the card is closed). */
    readonly text: { file: string; line: number } | null;
    readonly layers: Layers;
    /** The place in CSS pixels of a point in the axes of the tab (the body axes, or the axes
     *  of a piece), as the camera draws it. */
    toScreen(point: [number, number, number]): { x: number; y: number };
    /** The place in CSS pixels of the centre of the box of a shown part, or null. */
    project(thing: string): { x: number; y: number } | null;
    /** The rectangle in CSS pixels of the box of a shown part, or null. */
    screenBox(thing: string): Rect | null;
    /** The place in CSS pixels of the mark of a thing (a ball, a puck), or null. */
    markAt(key: string): { x: number; y: number } | null;
    /** The time of the build of the search tree of each reference, ms (a measure). */
    readonly treeMs: Record<string, number>;
    /** A test hook: fit all in `free` as if panels covered the rest of the window. */
    fitIn(free: Rect): void;
    /** The times of the open (a measure, read only). */
    readonly times: OpenTimes;
    /** The count of the craft messages that the page took (a test waits for a new one). */
    readonly crafts: number;
    /** The keys of the things whose mass marks are visible now (view/mass_marks.ts). */
    readonly marks: string[];
    /** What a click at (x, y), CSS pixels of the window, would select now in the active tab
     *  (no change): in a piece tab, the thing of the piece (its written id); null for empty
     *  space. */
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
    /** The grid (view/grid.ts): the size of what the tab draws that its step comes from (null:
     *  no size), the step, the count of its lines and the count of the drawn segments, and the
     *  place in CSS pixels where the three axis lines start. */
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
  const pointed = new Pointed();
  const times = new OpenTimes();
  let canvas: HTMLCanvasElement;
  /** The cards of the page: F8 opens the text card through it (`showSelected`). */
  let workbench = $state.raw<ReturnType<typeof Workbench> | null>(null);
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
    link.onmessage((message) => times.message(message, performance.now()));
    session.connect(link);
    return () => link.close();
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
        s.afterDraw(() => times.frame(performance.now()));
        s.afterDraw(() => relabel(d)); // the labels follow what is drawn
        pointer = new ViewPointer(canvas, {
          click: (x, y) => {
            if (popoverOpen) return;
            const { layers, selection } = tabs.active;
            const hit = d.pick(x, y, scene, layers, selection.things, shows);
            pointed.click(hit, selection, axesOfTab(tabs.active.use).words);
          },
          hover: (x, y) => {
            const { layers, selection } = tabs.active;
            pointed.hovered(
              d.pick(x, y, scene, layers, selection.things, shows, "hover"),
              x,
              y,
              scene?.names ?? NO_NAMES,
            );
          },
          leave: () => pointed.hovered(null, 0, 0, NO_NAMES),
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
            const { selection } = tabs.active;
            return { things: [...selection.things], from: selection.from };
          },
          get text() {
            const { shown } = tabs.active.text;
            return shown === null ? null : { ...shown };
          },
          get layers() {
            return tabs.active.layers;
          },
          toScreen: (point) => s.toScreen(new Vector3(...point)),
          project: (thing) => d.screenOf(thing),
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
          get crafts() {
            return crafts;
          },
          pickAt(x: number, y: number) {
            const { layers, selection } = tabs.active;
            const hit = d.pick(x, y, scene, layers, selection.things, shows);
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

  // The layers of each tab follow the references of the session (a new tab too); a new craft
  // closes the tabs whose piece went, and in each tab the selection, the isolation and the open
  // rows keep what it still has, by name (tabs.svelte.ts). (These come before the effect of the
  // view: it reads them.)
  $effect(() => {
    const references = new Map(session.references);
    const list = tabs.list;
    untrack(() => {
      for (const tab of list) tab.layers.takeReferences(references);
    });
  });
  // The session gives the key of the kept list of tabs: the top file. A new session message of
  // the same top file (a new connection, new files) keeps the tabs. (This comes before the
  // effect of the craft: the craft of the same flush closes a kept tab whose piece went.)
  $effect(() => {
    const { folder, top } = session;
    if (folder === null || top === null) return;
    untrack(() => tabs.remember(`studio.tabs.${folder}/${top}`));
  });
  /** The count of the craft messages that the page took (`__studio.crafts`). */
  let crafts = 0;
  $effect(() => {
    const craft = session.craft;
    if (craft !== null) crafts += 1;
    untrack(() => tabs.take(craft));
  });
  // The view of each tab: the stage gives its view to the tab that is left, and gets the view
  // of the tab that is entered (no view yet: the first view of that tab).
  $effect(() => {
    const d = drawing;
    if (d === null) return;
    return tabs.wire({ now: () => d.viewOfTab(), enter: (v) => d.enter(v) });
  });

  // A change of tab: the hover and the box of a pick of the tab that was left go (the box is
  // at a place of the view of that tab).
  let pointedTab = tabs.active.id;
  $effect(() => {
    const id = tabs.active.id;
    if (id === pointedTab) return;
    pointedTab = id;
    untrack(() => pointed.clear());
  });

  // An act of the person on the selection or in the text ends the first view (first_view.ts).
  watchActs(
    () => tabs.active.selection,
    () => drawing?.person(),
  );

  // The view cube and the body axes hide with the cards (F9). (This effect comes before the
  // effect of the covers: the fit of the first view after F9 does not keep out from under a
  // hidden cube.)
  $effect(() => {
    if (drawing === null) return;
    drawing.cube.show(cardsShown);
  });

  // The text card opens, closes or is made small, or F9 hides or shows the cards: the free
  // area changes with no act on the camera or the selection. The first view fits again while
  // it is open (first_view.ts); it does not end. (This effect runs after the cards are in
  // the page or out of it: the fit reads their rectangles.)
  let lastCovers = "";
  $effect(() => {
    const { open, small } = tabs.active.text;
    const covers = `${open} ${small} ${cardsShown}`;
    if (covers === lastCovers) return;
    lastCovers = covers;
    untrack(() => {
      drawing?.covers();
      if (drawing) relabel(drawing); // a card can cover a label with no new frame
    });
  });

  /** The scene of the active tab (view/tab_scene.ts): the one place that decides it. The view,
   *  the pick, the labels, the foot line and the cards read it at the time of use. */
  const scene = $derived(
    sceneOfTab(session.scene, session.craft, tabs.active.use),
  );
  /** No name on the screen: a tab with no scene. */
  const NO_NAMES: ReadonlyMap<string, string> = new Map();
  // Mesh or a gate is selected: the lattice of each part shows; Mass: each mark of the mass.
  const shows = $derived<Shows>({
    mesh: meshShown(tabs.active.selection),
    mass: massShown(tabs.active.selection),
  });
  /** The step of the grid of the view (view/grid.ts), or null before the view starts. */
  let gridStep = $state<number | null>(null);
  /** The words of the foot line for the grid: null when its layer is off. */
  const gridWords = $derived(
    gridStep !== null &&
      shownOf(scene, tabs.active.layers, shows, tabs.active.selection.things)
        .grid
      ? gridText(gridStep)
      : null,
  );
  // The view follows the session, the active tab with its scene, the layers and the selection.
  $effect(() => {
    const { layers, selection, use } = tabs.active;
    const removed = drawing?.update(
      session,
      { use, scene },
      layers,
      selection.things,
      shows,
    );
    if (drawing) untrack(() => times.applied(session, performance.now()));
    if (drawing)
      untrack(() => {
        if (drawing && drawing.grid.step_m !== gridStep)
          gridStep = drawing.grid.step_m;
      });
    // the box and the hover of a thing that went or was made again go too; the box of a
    // group that is hidden or isolated away goes
    if (removed) untrack(() => pointed.forget(removed));
    if (drawing)
      untrack(() =>
        pointed.keepShown(shownOf(scene, layers, shows, selection.things)),
      );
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
    const { layers, selection } = tabs.active;
    const labels = d.labels(scene, layers, selection.things, shows);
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

  /** The key F8 and the switch of the ribbon: close the text card when it shows whole; else
   *  open it at the line of the selected thing (a small card and hidden cards show again; in a
   *  piece tab a value of the top file goes to the craft tab: Workbench `showSelected`). */
  function toggleText(): void {
    const focus = tabs.active.text;
    if (focus.open && !focus.small && cardsShown) {
      focus.close();
      return;
    }
    cardsShown = true;
    workbench?.showSelected();
  }

  /** The key F9 and the tool `Hide the cards` of Quick find. */
  function toggleCards(): void {
    cardsShown = !cardsShown;
  }

  const onkey = keyHandler({
    toggle_panels: toggleCards,
    toggle_text: toggleText,
    quick_find: () => (findOpen = true),
  });
</script>

<svelte:window onkeydown={onkey} />

<canvas bind:this={canvas} class="view"></canvas>
<!-- before the shell: the cards are drawn over the labels -->
<MarkLabels labels={markLabels} {covered} />

<Workbench
  bind:this={workbench}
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
  ontext={toggleText}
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
</style>
