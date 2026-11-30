// The start of the 3-D view: the font faces of the page, the renderer, the stage with its
// lights, and the colours of the theme. The page calls `startStage` one time.
import { DirectionalLight, HemisphereLight } from "three/webgpu";
import { backendOfParameter, startRenderer, type Backend } from "./renderer.ts";
import { Stage } from "./stage.ts";

export type Started = { stage: Stage; backend: Backend; text: string };

/** Start the renderer and the stage with its lights; null when the page stopped during the
 *  start of the renderer. A fault after the renderer started disposes it. */
export async function startStage(
  canvas: HTMLCanvasElement,
  stopped: () => boolean,
): Promise<Started | null> {
  // Each font face of the page loads before the view cube is made: the cube draws its words
  // again and asks for a frame at each font load (cube.ts).
  await Promise.all(
    [...document.fonts].map((face) => face.load().catch(() => face)),
  );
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

/** The value of a custom property of theme.css. */
export function cssValue(name: string): string {
  return getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
}

/** The eight colours of the parts in theme.css. */
export function partColours(): string[] {
  return Array.from({ length: 8 }, (_, k) => cssValue(`--part-${k + 1}`));
}
