// The stage draws a frame only on demand: no animation loop. The renderer is a fake that counts
// its frames; the animation frames are those of the test environment.
import { expect, test } from "vitest";
import type { WebGPURenderer } from "three/webgpu";
import { START_VIEW } from "./camera.ts";
import { Stage } from "./stage.ts";

/** Wait for `count` animation frames. */
const frames = (count: number) =>
  new Promise<void>((done) => {
    const next = (left: number) =>
      left === 0 ? done() : requestAnimationFrame(() => next(left - 1));
    next(count);
  });

test("a frame only on demand: the requests before the next frame give one frame; with no request no frame comes", async () => {
  let drawn = 0;
  const renderer = {
    domElement: document.createElement("canvas"),
    setClearColor() {},
    setPixelRatio() {},
    setSize() {},
    render() {
      drawn += 1;
    },
    dispose() {},
  } as unknown as WebGPURenderer;
  const stage = new Stage(renderer, "#ffffff");
  await frames(3);
  const start = stage.frames;
  // three requests before the next frame: a new view, then two requests of their own
  stage.setView({ ...START_VIEW, ortho: true });
  stage.invalidate();
  stage.invalidate();
  await frames(3);
  expect(stage.frames).toBe(start + 1);
  expect(drawn).toBe(stage.frames);
  // no request: no frame in many animation frames
  await frames(10);
  expect(stage.frames).toBe(start + 1);
  stage.dispose();
});
