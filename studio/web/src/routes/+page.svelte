<script lang="ts">
  // The page of the studio: the link to the server, the drawn craft, the camera and its bar,
  // the axes marker, the band and the jobs.
  import "#lib/theme.css";
  import {
    Box3,
    DirectionalLight,
    HemisphereLight,
    Vector3,
  } from "three/webgpu";
  import { Link } from "#lib/link/client.ts";
  import { bandOf, Session } from "#lib/link/session.svelte.ts";
  import Band from "#lib/panels/Band.svelte";
  import JobStrip from "#lib/panels/JobStrip.svelte";
  import ViewBar from "#lib/panels/ViewBar.svelte";
  import { AxesMarker } from "#lib/view/axes.ts";
  import {
    fit,
    freeArea,
    preset,
    START_VIEW,
    withCamera,
    type PresetName,
    type Rect,
    type ViewState,
  } from "#lib/view/camera.ts";
  import { Controls } from "#lib/view/controls.ts";
  import {
    added,
    FIRST_VIEW,
    firstView,
    partsComplete,
    settled,
    type FirstViewEvent,
  } from "#lib/view/first_view.ts";
  import { CraftView } from "#lib/view/craft.ts";
  import {
    backendOfParameter,
    failureText,
    startRenderer,
    type Backend,
  } from "#lib/view/renderer.ts";
  import { Stage } from "#lib/view/stage.ts";

  /** What the end-to-end tests read. */
  type Studio = {
    backend: Backend;
    readonly frames: number;
    readonly view: ViewState;
    /** The number of parts drawn. */
    readonly drawnParts: number;
    /** The free area of the window now. */
    readonly free: Rect;
    /** The place in CSS pixels of a point in body axes, as the camera draws it. */
    toScreen(body: [number, number, number]): { x: number; y: number };
    /** A test hook: fit all in `free` as if panels covered the rest of the window. */
    fitIn(free: Rect): void;
  };

  const session = new Session();
  let canvas: HTMLCanvasElement;
  let stage = $state.raw<Stage | null>(null);
  let craft = $state.raw<CraftView | null>(null);
  /** The view state of the stage, for the bar. */
  let view = $state.raw<ViewState>(START_VIEW);
  /** The first view of the session (first_view.ts). Not reactive: the effects write it. */
  let first = FIRST_VIEW;
  /** The names of the parts and of the references drawn after the last sync. */
  let drawnParts = new Set<string>();
  let drawnReferences = new Set<string>();

  // The link: the websocket of the host of the page.
  $effect(() => {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    const link = new Link(`${scheme}//${location.host}/ws`);
    session.connect(link);
    return () => link.close();
  });

  // The view. A component that is destroyed during the start sets nothing and keeps nothing.
  $effect(() => {
    let made: Stage | null = null;
    let drawn: CraftView | null = null;
    let controls: Controls | null = null;
    let marker: AxesMarker | null = null;
    let stopped = false;
    start(() => stopped)
      .then((started) => {
        if (started === null) return;
        if (stopped) {
          started.stage.dispose(); // the stage disposes its renderer
          return;
        }
        const s = started.stage;
        drawn = new CraftView(partColours(), cssValue("--reference-colour"));
        s.add(drawn.group);
        controls = new Controls(s, canvas, () => person());
        const m = new AxesMarker();
        marker = m;
        document.body.append(m.element);
        m.update(s.view);
        s.watchView((v) => {
          view = v;
          m.update(v);
        });
        made = s;
        stage = s;
        craft = drawn;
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
            return drawn?.parts.size ?? 0;
          },
          get free() {
            return freeArea(s.size, []);
          },
          toScreen(body) {
            return s.toScreen(new Vector3(...body));
          },
          fitIn(free: Rect) {
            person();
            fitAll(s, s.view, free);
          },
        };
        (window as { __studio?: Studio }).__studio = studio;
      })
      .catch((error: unknown) => {
        if (!stopped) session.backend = failureText(error);
      });
    return () => {
      stopped = true;
      controls?.dispose();
      marker?.dispose();
      drawn?.dispose();
      made?.dispose(); // the stage forgets its watchers
      craft = null;
      stage = null;
      delete (window as { __studio?: Studio }).__studio;
    };
  });

  /** Start the renderer and the stage with its lights; null when the page stopped during the
   *  start of the renderer. A fault after the renderer started disposes it. */
  async function start(
    stopped: () => boolean,
  ): Promise<{ stage: Stage; backend: Backend; text: string } | null> {
    const want = backendOfParameter(location.search);
    const { renderer, backend, text } = await startRenderer(canvas, want);
    if (stopped()) {
      renderer.dispose();
      return null;
    }
    let s: Stage | null = null;
    try {
      s = new Stage(renderer, cssValue("--view-background"));
      const sky = new HemisphereLight(0xffffff, 0x445566, 1.6);
      sky.position.set(0, 0, 1);
      const sun = new DirectionalLight(0xffffff, 1.6);
      sun.position.set(2, -1, 4); // world, z up: ahead, to starboard, above
      s.scene.add(sky, sun);
    } catch (error) {
      if (s === null) renderer.dispose();
      else s.dispose(); // the stage disposes its renderer
      throw error;
    }
    return { stage: s, backend, text };
  }

  // The craft: the objects follow the session; one frame for each change. The camera moves
  // by itself only in the first view of the session (first_view.ts): the three-quarter view,
  // fitted to all that is drawn, again for each new part or reference, until the person moves
  // the camera or the session is settled.
  $effect(() => {
    const s = stage;
    const drawn = craft;
    if (s === null || drawn === null) return;
    const changed = drawn.sync(
      session.scene,
      session.parts,
      session.references,
    );
    const events: FirstViewEvent[] = [];
    if (session.scene)
      events.push({ type: "scene", generation: session.scene.generation });
    if (added(drawnParts, drawn.parts.keys())) events.push({ type: "part" });
    if (added(drawnReferences, drawn.references.keys()))
      events.push({ type: "reference" });
    drawnParts = new Set(drawn.parts.keys());
    drawnReferences = new Set(drawn.references.keys());
    const things = Object.keys(session.craft?.things ?? {});
    if (settled(session.jobs, things, session.references.keys())) {
      const sceneParts = (session.scene?.parts ?? []).map((part) => part.name);
      events.push({
        type: "settled",
        sceneHasParts: sceneParts.length > 0,
        partsComplete: partsComplete(sceneParts, drawnParts, session.jobs),
      });
    }
    let fitNow = false;
    for (const event of events) {
      const step = firstView(first, event);
      first = step.state;
      fitNow ||= step.fit;
    }
    if (fitNow) fitAll(s, preset("three_quarter", s.view));
    else if (changed) s.invalidate();
  });

  /** The person moved the camera: the first view ends. */
  function person(): void {
    first = firstView(first, { type: "person" }).state;
  }

  /** Show all that is drawn in the free area of the window, seen as in `from`. */
  function fitAll(
    s: Stage,
    from: ViewState = s.view,
    free: Rect = freeArea(s.size, []), // no panel yet: Task 8
  ): void {
    s.scene.updateMatrixWorld();
    const box = new Box3().setFromObject(s.root); // view axes: the root is turned
    s.setView(fit(box, from, s.size, free));
  }

  function showFit(): void {
    person();
    if (stage) fitAll(stage);
  }

  function showPreset(name: PresetName): void {
    person();
    if (stage) stage.setView(preset(name, stage.view));
  }

  function showCamera(ortho: boolean): void {
    person();
    if (stage) stage.setView(withCamera(stage.view, ortho));
  }

  function cssValue(name: string): string {
    return getComputedStyle(document.documentElement)
      .getPropertyValue(name)
      .trim();
  }

  /** The eight colours of the parts in theme.css. */
  function partColours(): string[] {
    return Array.from({ length: 8 }, (_, k) => cssValue(`--part-${k + 1}`));
  }
</script>

<canvas bind:this={canvas} class="view"></canvas>

<ViewBar
  ortho={view.ortho}
  onfit={showFit}
  onpreset={showPreset}
  oncamera={showCamera}
/>
<Band lines={bandOf(session)} backend={session.backend} />
<JobStrip jobs={session.jobs} onstop={(job) => session.stop(job)} />

<style>
  .view {
    position: fixed;
    inset: 0;
    width: 100vw;
    height: 100vh;
    display: block;
  }
</style>
