// The 3-D view: one scene, one camera, a frame only on demand (no animation loop).
import {
  Color,
  Group,
  Object3D,
  PerspectiveCamera,
  Scene,
  Vector3,
} from "three/webgpu";
import type { WebGPURenderer } from "three/webgpu";

export class Stage {
  /** The world: z up. Lights go here. */
  readonly scene = new Scene();
  /** Body axes (+x forward, +y starboard, +z down): half a turn about x shows them with z up. */
  readonly root = new Group();
  readonly camera = new PerspectiveCamera(45, 1, 0.01, 1000);
  /** The number of frames drawn. */
  frames = 0;

  private readonly renderer: WebGPURenderer;
  private readonly canvas: HTMLCanvasElement;
  private readonly resize: ResizeObserver;
  private wanted = false;
  private request = 0;

  constructor(renderer: WebGPURenderer, background: string) {
    this.renderer = renderer;
    this.canvas = renderer.domElement;
    this.root.rotation.x = Math.PI; // the one root rotation; no array is changed
    this.scene.add(this.root);
    this.camera.up.set(0, 0, 1);
    renderer.setClearColor(new Color(background), 1);
    renderer.setPixelRatio(window.devicePixelRatio);
    this.resize = new ResizeObserver(() => this.fit());
    this.resize.observe(this.canvas);
    this.fit();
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
      this.renderer.render(this.scene, this.camera);
      this.frames += 1;
    });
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

  dispose(): void {
    this.resize.disconnect();
    cancelAnimationFrame(this.request);
    this.wanted = false;
    this.renderer.dispose();
  }

  private fit(): void {
    const width = this.canvas.clientWidth;
    const height = this.canvas.clientHeight;
    if (width === 0 || height === 0) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.invalidate();
  }
}
