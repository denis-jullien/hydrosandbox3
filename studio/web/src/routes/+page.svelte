<script lang="ts">
  // The trial page of step 1: the WebGL2 back end and the blocks of @svgrid/grid.
  import "#lib/theme.css";
  import {
    AxesHelper,
    BoxGeometry,
    DirectionalLight,
    HemisphereLight,
    Mesh,
    MeshStandardNodeMaterial,
    Vector3,
  } from "three/webgpu";
  import Button from "#lib/blocks/Button.svelte";
  import Panel from "#lib/blocks/Panel.svelte";
  import Tree, { type TreeNode } from "#lib/blocks/Tree.svelte";
  import {
    backendOf,
    backendOfParameter,
    browserHasWebGpu,
    chooseBackend,
    makeRenderer,
  } from "#lib/view/renderer.ts";
  import { Stage } from "#lib/view/stage.ts";

  /** The box of the trial, in body axes (+x forward, +y starboard, +z down), metres. */
  const BOX_CENTRE = new Vector3(1, 0.5, 0.3);

  const nodes: TreeNode[] = [
    {
      id: "first",
      label: "first node",
      children: [{ id: "first.child", label: "child of first" }],
    },
    {
      id: "second",
      label: "second node",
      children: [{ id: "second.child", label: "child of second" }],
    },
    {
      id: "third",
      label: "third node",
      children: [{ id: "third.child", label: "child of third" }],
    },
  ];

  let canvas: HTMLCanvasElement;
  let selected = $state<string | null>(null);
  let clicks = $state(0);
  let backendText = $state("");

  $effect(() => {
    let stage: Stage | null = null;
    let stopped = false;
    (async () => {
      const want = backendOfParameter(location.search);
      const hasWebGpu = await browserHasWebGpu();
      const renderer = await makeRenderer(
        canvas,
        chooseBackend(want, hasWebGpu),
      );
      if (stopped) {
        renderer.dispose();
        return;
      }
      const backend = backendOf(renderer);
      backendText =
        backend === "webgpu"
          ? "WebGPU"
          : want === "webgl2"
            ? "WebGL2 (asked by the page parameter)"
            : "WebGL2 (this browser has no WebGPU)";

      const background = getComputedStyle(document.documentElement)
        .getPropertyValue("--view-background")
        .trim();
      const s = new Stage(renderer, background);
      stage = s;
      s.camera.position.set(3.2, -3.6, 1.6); // world, z up: ahead of the box, to starboard, above
      s.camera.lookAt(0.5, -0.25, -0.15);

      const sky = new HemisphereLight(0xffffff, 0x445566, 1.2);
      sky.position.set(0, 0, 1);
      const sun = new DirectionalLight(0xffffff, 2);
      sun.position.set(2, -1, 4);
      s.scene.add(sky, sun);

      const box = new Mesh(
        new BoxGeometry(0.4, 0.2, 0.1),
        new MeshStandardNodeMaterial({ color: 0xe8a33d }),
      );
      box.position.copy(BOX_CENTRE);
      s.add(box);
      s.add(new AxesHelper(0.5)); // body axes: red x forward, green y starboard, blue z down

      const studio = {
        backend,
        get frames() {
          return s.frames;
        },
        /** The centre of the box in CSS pixels, for the end-to-end test. */
        boxCentre: () => s.toScreen(BOX_CENTRE),
      };
      (window as unknown as { __studio: typeof studio }).__studio = studio;
    })();
    return () => {
      stopped = true;
      stage?.dispose();
    };
  });
</script>

<canvas bind:this={canvas} class="view"></canvas>

<div class="left">
  <Panel title="Tree" width={260}>
    <Tree {nodes} {selected} onselect={(id) => (selected = id)} />
    <p class="note">Selected: {selected ?? "none"}</p>
  </Panel>
</div>

<div class="right">
  <Panel title="Actions" width={220}>
    <Button label="Count a click" onclick={() => (clicks += 1)} />
    <p class="note">Clicks: {clicks}</p>
  </Panel>
</div>

<p class="backend">Back end: {backendText || "starting"}</p>

<style>
  .view {
    position: fixed;
    inset: 0;
    width: 100vw;
    height: 100vh;
    display: block;
  }
  .left,
  .right {
    position: fixed;
    top: var(--gap);
  }
  .left {
    left: var(--gap);
  }
  .right {
    right: var(--gap);
  }
  .note {
    margin: var(--gap) 0 0;
    color: var(--panel-muted);
    font-size: var(--font-size-small);
  }
  .backend {
    position: fixed;
    right: var(--gap);
    bottom: var(--gap);
    margin: 0;
    padding: 4px 8px;
    border-radius: 6px;
    background: var(--panel-background);
    color: var(--panel-text);
    font-size: var(--font-size-small);
  }
</style>
