// The 3-D view: one scene, two cameras (perspective and orthographic) set from one view state,
// a frame only on demand (no animation loop).
import {
  Color,
  Group,
  Object3D,
  OrthographicCamera,
  PerspectiveCamera,
  Ray,
  Raycaster,
  RenderTarget,
  Scene,
  Vector2,
  Vector3,
} from "three/webgpu";
import type { WebGPURenderer } from "three/webgpu";
import { applyView, START_VIEW, type Size, type ViewState } from "./camera.ts";
import { backendOf } from "./renderer.ts";

/** The pixels of one frame: RGBA, 4 bytes for each pixel, the first row at the top. */
export type Frame = { width: number; height: number; data: Uint8Array };

export class Stage {
  /** The world: z up. Lights go here. */
  readonly scene = new Scene();
  /** Body axes (+x forward, +y starboard, +z down): half a turn about x shows them with z up. */
  readonly root = new Group();
  /** The number of frames drawn. */
  frames = 0;

  private readonly perspective = new PerspectiveCamera();
  private readonly orthographic = new OrthographicCamera();
  private current: ViewState = Object.freeze({ ...START_VIEW });
  private readonly watchers = new Set<(view: ViewState) => void>();
  private readonly beforeDraws = new Set<() => void>();
  private readonly afterDraws = new Set<() => void>();
  /** The renderer of the canvas; the stage disposes it. The view cube (cube.ts) draws over
   *  each frame with it: the package of the cube takes the renderer itself. */
  readonly renderer: WebGPURenderer;
  private readonly canvas: HTMLCanvasElement;
  private readonly resize: ResizeObserver;
  private wanted = false;
  private request = 0;

  constructor(renderer: WebGPURenderer, background: string) {
    this.renderer = renderer;
    this.canvas = renderer.domElement;
    this.root.rotation.x = Math.PI; // the one root rotation; no array is changed
    this.scene.add(this.root);
    renderer.setClearColor(new Color(background), 1);
    renderer.setPixelRatio(window.devicePixelRatio);
    this.applyView(); // the cameras are ready (z up) before the first resize
    this.resize = new ResizeObserver(() => this.fit());
    this.resize.observe(this.canvas);
    this.fit();
  }

  /** The view state of the cameras (frozen). */
  get view(): ViewState {
    return this.current;
  }

  /** The camera that the view state names (`view.ortho`). The orbit controls move it. */
  get camera(): PerspectiveCamera | OrthographicCamera {
    return this.current.ortho ? this.orthographic : this.perspective;
  }

  /** The size of the canvas in CSS pixels. */
  get size(): Size {
    return { w: this.canvas.clientWidth, h: this.canvas.clientHeight };
  }

  /** Set the two cameras from `view`, tell each watcher, and draw one frame. */
  setView(view: ViewState): void {
    this.current = Object.freeze({ ...view });
    this.applyView();
    for (const watcher of this.watchers) watcher(this.current);
    this.invalidate();
  }

  /** Call `watcher` after each `setView`. The result removes it. */
  watchView(watcher: (view: ViewState) => void): () => void {
    this.watchers.add(watcher);
    return () => this.watchers.delete(watcher);
  }

  /** Call `hook` just before each frame is drawn (the view and the size are those of that
   *  frame). The result removes it. */
  beforeDraw(hook: () => void): () => void {
    this.beforeDraws.add(hook);
    return () => this.beforeDraws.delete(hook);
  }

  /** Call `hook` just after each frame is drawn. The result removes it. */
  afterDraw(hook: () => void): () => void {
    this.afterDraws.add(hook);
    return () => this.afterDraws.delete(hook);
  }

  /** Add an object in body axes. */
  add(object: Object3D): void {
    this.root.add(object);
    this.invalidate();
  }

  /** Ask for one frame. Many calls before the next frame give one frame. */
  invalidate(): void {
    if (this.wanted) return;
    this.wanted = true;
    this.request = requestAnimationFrame(() => {
      this.wanted = false;
      for (const hook of this.beforeDraws) hook();
      this.renderer.render(this.scene, this.camera);
      this.frames += 1;
      for (const hook of this.afterDraws) hook();
    });
  }

  /**
   * A test hook: draw one frame into a render target of the size of the canvas (device pixels)
   * and read it back from the GPU. A headless screenshot of a WebGPU canvas is blank; this
   * read-back is not. The hooks before a frame run first, then the scene, then `over` (the view
   * cube). The hooks after a frame do not run, the canvas is not drawn and `frames` does not
   * change. The bytes are in the linear working colour space of three.js (Linear sRGB) with no
   * tone mapping: a render target gets no output conversion, so they are darker than the
   * screen. Convert each channel with the sRGB transfer function to compare with the screen.
   */
  async capture(over: () => void): Promise<Frame> {
    const r = this.renderer;
    const { width, height } = this.canvas;
    const target = new RenderTarget(width, height, { samples: r.samples });
    try {
      for (const hook of this.beforeDraws) hook();
      const previous = r.getRenderTarget();
      r.setRenderTarget(target);
      try {
        r.render(this.scene, this.camera);
        over();
      } finally {
        r.setRenderTarget(previous);
      }
      const read = await r.readRenderTargetPixelsAsync(
        target,
        0,
        0,
        width,
        height,
      );
      const pixels = new Uint8Array(
        read.buffer,
        read.byteOffset,
        read.byteLength,
      );
      if (backendOf(r) === "webgpu") return { width, height, data: pixels };
      // WebGL2 reads the rows from the foot up
      const data = new Uint8Array(pixels.length);
      const row = width * 4;
      for (let y = 0; y < height; y++)
        data.set(
          pixels.subarray((height - 1 - y) * row, (height - y) * row),
          y * row,
        );
      return { width, height, data };
    } finally {
      target.dispose();
    }
  }

  /** The place in CSS pixels of the canvas of a point in body axes. */
  toScreen(body: Vector3): { x: number; y: number } {
    this.scene.updateMatrixWorld();
    const ndc = this.root.localToWorld(body.clone()).project(this.camera);
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: rect.left + ((ndc.x + 1) / 2) * rect.width,
      y: rect.top + ((1 - ndc.y) / 2) * rect.height,
    };
  }

  /** The ray in view axes (the world) through the place (x, y) in CSS pixels of the window,
   *  as the camera draws it. The world matrices are made current. */
  rayAt(x: number, y: number): Ray {
    this.scene.updateMatrixWorld();
    const rect = this.canvas.getBoundingClientRect();
    const ndc = new Vector2(
      ((x - rect.left) / rect.width) * 2 - 1,
      1 - ((y - rect.top) / rect.height) * 2,
    );
    const raycaster = new Raycaster();
    raycaster.setFromCamera(ndc, this.camera);
    return raycaster.ray.clone();
  }

  dispose(): void {
    this.resize.disconnect();
    this.watchers.clear();
    this.beforeDraws.clear();
    this.afterDraws.clear();
    cancelAnimationFrame(this.request);
    this.wanted = false;
    this.renderer.dispose();
  }

  /** Set both cameras, so that a switch of the camera finds the other one ready. A canvas
   *  with no size yet gets a square; the first resize sets the cameras again. */
  private applyView(): void {
    const size = this.size;
    const window = size.w > 0 && size.h > 0 ? size : { w: 1, h: 1 };
    applyView(this.perspective, this.current, window);
    applyView(this.orthographic, this.current, window);
  }

  /** A new size of the canvas keeps the view state. */
  private fit(): void {
    const { w, h } = this.size;
    if (w === 0 || h === 0) return;
    this.renderer.setSize(w, h, false);
    this.applyView();
    this.invalidate();
  }
}
