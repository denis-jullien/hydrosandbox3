<script lang="ts">
  // The page of the studio: the link to the server, the drawn craft, the band and the jobs.
  import "#lib/theme.css";
  import {
    Box3,
    DirectionalLight,
    HemisphereLight,
    Sphere,
    Vector3,
  } from "three/webgpu";
  import { Link } from "#lib/link/client.ts";
  import { bandOf, Session } from "#lib/link/session.svelte.ts";
  import Band from "#lib/panels/Band.svelte";
  import JobStrip from "#lib/panels/JobStrip.svelte";
  import { CraftView } from "#lib/view/craft.ts";
  import {
    backendOfParameter,
    failureText,
    startRenderer,
    type Backend,
  } from "#lib/view/renderer.ts";
  import { Stage } from "#lib/view/stage.ts";

  type Studio = { backend: Backend; readonly frames: number };

  const session = new Session();
  let canvas: HTMLCanvasElement;
  let stage = $state.raw<Stage | null>(null);
  let craft = $state.raw<CraftView | null>(null);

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
    let view: CraftView | null = null;
    let stopped = false;
    start(() => stopped)
      .then((started) => {
        if (started === null) return;
        if (stopped) {
          started.stage.dispose(); // the stage disposes its renderer
          return;
        }
        const s = started.stage;
        view = new CraftView(partColours(), cssValue("--reference-colour"));
        s.add(view.group);
        made = s;
        stage = s;
        craft = view;
        session.backend = `Back end: ${started.text}`;
        const studio: Studio = {
          backend: started.backend,
          get frames() {
            return s.frames;
          },
        };
        (window as { __studio?: Studio }).__studio = studio;
      })
      .catch((error: unknown) => {
        if (!stopped) session.backend = failureText(error);
      });
    return () => {
      stopped = true;
      view?.dispose();
      made?.dispose();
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

  // The craft: the objects follow the session; one frame for each change.
  $effect(() => {
    const s = stage;
    const view = craft;
    if (s === null || view === null) return;
    if (view.sync(session.scene, session.parts, session.references)) {
      fit(s);
      s.invalidate();
    }
  });

  /** A temporary first camera on all that is drawn, after each change: ahead, to starboard and
   *  above. Task 7 replaces it. */
  function fit(s: Stage): void {
    s.scene.updateMatrixWorld();
    const box = new Box3().setFromObject(s.root);
    if (box.isEmpty()) return;
    const sphere = box.getBoundingSphere(new Sphere());
    const half = (s.camera.fov * Math.PI) / 360;
    const distance = (1.15 * sphere.radius) / Math.sin(half);
    const direction = new Vector3(1, -1.2, 0.7).normalize(); // world: x forward, -y starboard, z up
    s.camera.position.copy(sphere.center).addScaledVector(direction, distance);
    s.camera.near = distance / 100;
    s.camera.far = distance * 10;
    s.camera.updateProjectionMatrix();
    s.camera.lookAt(sphere.center);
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
