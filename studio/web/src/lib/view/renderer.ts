// The back end of the 3-D view: WebGPU, or WebGL2 through the same renderer of three.js.
import { WebGPURenderer } from "three/webgpu";

export type Backend = "webgpu" | "webgl2";

/** The back end to use. The page parameter `gl=webgl2` wins; WebGPU only when the browser has it. */
export function chooseBackend(
  want: Backend | null,
  hasWebGpu: boolean,
): Backend {
  if (want === "webgl2") return "webgl2";
  return hasWebGpu ? "webgpu" : "webgl2";
}

/** The back end that the page parameter `gl` asks for, or null. */
export function backendOfParameter(search: string): Backend | null {
  const gl = new URLSearchParams(search).get("gl");
  return gl === "webgl2" || gl === "webgpu" ? gl : null;
}

/** True when the browser gives a WebGPU adapter (`navigator.gpu` alone is not sufficient). */
export async function browserHasWebGpu(): Promise<boolean> {
  const gpu = (
    navigator as Navigator & { gpu?: { requestAdapter(): Promise<unknown> } }
  ).gpu;
  if (!gpu) return false;
  try {
    return (await gpu.requestAdapter()) !== null;
  } catch {
    return false;
  }
}

/** A renderer on `canvas` with the back end `backend`, ready to draw. */
export async function makeRenderer(
  canvas: HTMLCanvasElement,
  backend: Backend,
): Promise<WebGPURenderer> {
  const renderer = new WebGPURenderer({
    canvas,
    antialias: true,
    forceWebGL: backend === "webgl2",
  });
  await renderer.init();
  return renderer;
}

/** The back end that the renderer really uses (three.js can fall back to WebGL2 by itself). */
export function backendOf(renderer: WebGPURenderer): Backend {
  const backend = renderer.backend as { isWebGPUBackend?: boolean };
  return backend.isWebGPUBackend ? "webgpu" : "webgl2";
}
