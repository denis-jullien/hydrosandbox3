<script lang="ts">
  // The page of the studio: the link to the server, the drawn view (view/drawing.ts) with the
  // layers and the one selection, the floating panels (panels/Workbench.svelte) with the text
  // panel, the band, and the key map (keys.ts).
  import { untrack } from "svelte";
  import { Vector3 } from "three/webgpu";
  import { keyHandler } from "#lib/keys.ts";
  import { Link } from "#lib/link/client.ts";
  import { bandOf, Session } from "#lib/link/session.svelte.ts";
  import Band from "#lib/panels/Band.svelte";
  import PickLabels from "#lib/panels/PickLabels.svelte";
  import { freeNow } from "#lib/panels/covers.ts";
  import { keysOfTree, meshShown } from "#lib/panels/tree.ts";
  import Workbench from "#lib/panels/Workbench.svelte";
  import { Layers } from "#lib/state/layers.svelte.ts";
  import { Pointed } from "#lib/state/pointed.svelte.ts";
  import { Selection } from "#lib/state/selection.svelte.ts";
  import { TextFocus } from "#lib/state/text.svelte.ts";
  import { OpenTimes } from "#lib/state/times.ts";
  import {
    START_VIEW,
    type PresetName,
    type Rect,
    type ViewState,
  } from "#lib/view/camera.ts";
  import { Drawing } from "#lib/view/drawing.ts";
  import { ViewPointer } from "#lib/view/pointer.ts";
  import { failureText, type Backend } from "#lib/view/renderer.ts";
  import { shownOf } from "#lib/view/show.ts";
  import { startStage } from "#lib/view/start.ts";

  /** What the end-to-end tests read. */
  type Studio = {
    backend: Backend;
    readonly frames: number;
    readonly view: ViewState;
    readonly drawnParts: number;
    /** The free area of the window now. */
    readonly free: Rect;
    readonly selection: { things: readonly string[]; from: string | null };
    /** The mark that the text panel shows: the file and the line of the key, or null. */
    readonly text: { file: string; line: number } | null;
    readonly layers: Layers;
    /** The place in CSS pixels of a point in body axes, as the camera draws it. */
    toScreen(body: [number, number, number]): { x: number; y: number };
    /** The place in CSS pixels of the centre of the box of a shown part, or null. */
    project(thing: string): { x: number; y: number } | null;
    /** The time of the build of the search tree of each reference, ms (a measure). */
    readonly treeMs: Record<string, number>;
    /** A test hook: fit all in `free` as if panels covered the rest of the window. */
    fitIn(free: Rect): void;
    /** The times of the open (a measure, read only). */
    readonly times: OpenTimes;
  };

  const session = new Session();
  const selection = new Selection();
  const layers = new Layers();
  const pointed = new Pointed();
  const focus = new TextFocus();
  const times = new OpenTimes();
  let canvas: HTMLCanvasElement;
  let drawing = $state.raw<Drawing | null>(null);
  /** The view state of the stage, for the bar. */
  let view = $state.raw<ViewState>(START_VIEW);
  /** False after F9: the view alone (the band stays when it has a message). */
  let panelsShown = $state(true);
  /** The right edge of the panels at the left and the gap after them, CSS pixels. */
  let freeLeft = $state(0);
  /** The width of the text panel at the right with its gaps, CSS pixels. */
  let freeRight = $state(0);
  /** The height of the job strip at the foot, CSS pixels. */
  let stripHeight = $state(0);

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
        pointer = new ViewPointer(canvas, {
          click: (x, y) =>
            pointed.click(
              d.pick(x, y, session, layers, selection.things),
              selection,
            ),
          hover: (x, y) =>
            pointed.hovered(
              d.pick(x, y, session, layers, selection.things, "hover"),
              x,
              y,
            ),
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
          get free() {
            return free();
          },
          get selection() {
            return { things: [...selection.things], from: selection.from };
          },
          get text() {
            return focus.shown === null ? null : { ...focus.shown };
          },
          layers,
          toScreen: (body) => s.toScreen(new Vector3(...body)),
          project: (thing) => d.screenOf(thing),
          get treeMs() {
            return Object.fromEntries(d.craft.treeMs);
          },
          fitIn(area: Rect) {
            d.person();
            d.fitAll(s.view, area);
          },
          times,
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
      drawing = null;
      delete (window as { __studio?: Studio }).__studio;
    };
  });

  // The layers follow the references of the session; the selection and the isolation keep
  // the things of a new craft by name. (These come before the effect of the view: it reads them.)
  $effect(() => {
    const references = new Map(session.references);
    untrack(() => layers.takeReferences(references));
  });
  $effect(() => {
    const craft = session.craft;
    const names = Object.keys(craft?.things ?? {});
    const { groups, gates, places } = keysOfTree(craft?.tree ?? []);
    untrack(() => {
      selection.keep(names, groups, gates, places);
      layers.keepIsolated(names);
    });
  });

  // An act of the person on the selection or in the text ends the first view (first_view.ts).
  let lastActs = 0;
  $effect(() => {
    const acts = selection.acts;
    if (acts === lastActs) return;
    lastActs = acts;
    untrack(() => drawing?.person());
  });

  // The job strip shows, grows or goes: the first view fits again (first_view.ts).
  let lastStrip = 0;
  $effect(() => {
    const height = stripHeight;
    if (height === lastStrip) return;
    lastStrip = height;
    untrack(() => drawing?.covers());
  });

  // The view follows the session, the layers and the selection.
  // Mesh or a gate is selected: the lattice of each part shows.
  const mesh = $derived(meshShown(session.craft?.tree ?? [], selection));
  $effect(() => {
    const removed = drawing?.update(session, layers, selection.things, mesh);
    if (drawing) untrack(() => times.applied(session, performance.now()));
    // the box and the hover of a thing that went or was made again go too; the box of a
    // group that is hidden or isolated away goes
    if (removed) untrack(() => pointed.forget(removed));
    if (drawing)
      untrack(() =>
        pointed.keepShown(
          shownOf(session.scene, layers, mesh, selection.things),
        ),
      );
  });

  // The axes marker hides with the panels. The bar of the view centres in the strip right of
  // the panels at the left (`--free-left`); the band and the jobs centre in the strip between
  // them and the text panel (`--free-right`).
  $effect(() => {
    if (drawing) drawing.marker.element.hidden = !panelsShown;
  });
  $effect(() => {
    const left = panelsShown ? freeLeft : 0;
    const right = panelsShown ? freeRight : 0;
    const root = document.documentElement.style;
    root.setProperty("--free-left", `${left}px`);
    root.setProperty("--free-right", `${right}px`);
  });

  /** The place on the screen of the point of the box of a pick on a reference; it follows
   *  the view. */
  const boxAt = $derived.by(() => {
    const box = pointed.box;
    if (box === null || drawing === null) return null;
    void view; // a new view moves the box
    return drawing.stage.toScreen(new Vector3(...box.point));
  });

  /** The free area of the window now: the window when the panels are hidden. */
  function free(): Rect {
    const size = drawing?.stage.size ?? {
      w: window.innerWidth,
      h: window.innerHeight,
    };
    return freeNow(size, panelsShown);
  }

  /** A button of the view or of a panel: an action of the person on the camera. */
  function byPerson(act: (d: Drawing) => void): void {
    if (drawing === null) return;
    drawing.person();
    act(drawing);
  }

  const onkey = keyHandler({
    toggle_panels: () => (panelsShown = !panelsShown),
    show_text: () => {
      panelsShown = true;
      focus.goToSelected();
    },
  });
</script>

<svelte:window onkeydown={onkey} />

<canvas bind:this={canvas} class="view"></canvas>

<!-- F9 hides the panels; they keep their state (widths, small, open nodes, filter). -->
<div class="workbench" hidden={!panelsShown}>
  <Workbench
    {session}
    {selection}
    {layers}
    {focus}
    ortho={view.ortho}
    onfit={() => byPerson((d) => d.fitAll())}
    onpreset={(name: PresetName) => byPerson((d) => d.preset(name))}
    oncamera={(ortho) => byPerson((d) => d.camera(ortho))}
    onfitthings={() => byPerson((d) => d.fitThings(selection.things, session))}
    bind:freeLeft
    bind:freeRight
    bind:stripHeight
  />
</div>
<PickLabels
  hover={pointed.hover}
  box={pointed.box}
  {boxAt}
  onclose={() => pointed.closeBox()}
/>
<Band
  lines={bandOf(session)}
  backend={session.backend}
  showBackend={panelsShown}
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
