import { expect, test } from "vitest";
import type { WebGPURenderer } from "three/webgpu";
import {
  browserHasWebGpu,
  chooseBackend,
  failureText,
  startRenderer,
  type Backend,
} from "./renderer";

test("the page parameter wins, then WebGPU when the browser has it", () => {
  expect(chooseBackend("webgl2", true)).toBe("webgl2");
  expect(chooseBackend(null, true)).toBe("webgpu");
  expect(chooseBackend(null, false)).toBe("webgl2"); // no WebGPU: WebGL2 with no parameter
  expect(chooseBackend("webgpu", false)).toBe("webgl2");
});

const canvas = {} as HTMLCanvasElement;

/** A renderer as three.js gives it: `real` is the back end that it really uses. */
const fakeRenderer = (real: Backend) =>
  ({
    backend: { isWebGPUBackend: real === "webgpu" },
  }) as unknown as WebGPURenderer;

/** A fake `make` that records each call; `fails` are the back ends that reject. */
function fakeMake(fails: Backend[] = [], fallsBack = false) {
  const calls: Backend[] = [];
  const make = async (_canvas: HTMLCanvasElement, backend: Backend) => {
    calls.push(backend);
    if (fails.includes(backend)) throw new Error(`no ${backend} device`);
    return fakeRenderer(backend === "webgpu" && fallsBack ? "webgl2" : backend);
  };
  return { calls, make };
}

const has = (value: boolean) => async () => value;

test("WebGPU when the browser has it and it starts", async () => {
  const { calls, make } = fakeMake();
  const started = await startRenderer(canvas, null, make, has(true));
  expect(calls).toEqual(["webgpu"]);
  expect([started.backend, started.text]).toEqual(["webgpu", "WebGPU"]);
});

test("WebGL2 when the page parameter asks for it", async () => {
  const { calls, make } = fakeMake();
  const started = await startRenderer(canvas, "webgl2", make, has(true));
  expect(calls).toEqual(["webgl2"]);
  expect(started.text).toBe("WebGL2 (asked by the page parameter)");
});

test("WebGL2 when the browser has no WebGPU", async () => {
  const { calls, make } = fakeMake();
  const started = await startRenderer(canvas, null, make, has(false));
  expect(calls).toEqual(["webgl2"]);
  expect(started.text).toBe("WebGL2 (this browser has no WebGPU)");
});

test("a WebGPU start that rejects gets one retry with WebGL2", async () => {
  const { calls, make } = fakeMake(["webgpu"]);
  const started = await startRenderer(canvas, null, make, has(true));
  expect(calls).toEqual(["webgpu", "webgl2"]);
  expect([started.backend, started.text]).toEqual([
    "webgl2",
    "WebGL2 (WebGPU did not start)",
  ]);
});

test("a fall back of three.js by itself gives the same text", async () => {
  const { calls, make } = fakeMake([], true);
  const started = await startRenderer(canvas, null, make, has(true));
  expect(calls).toEqual(["webgpu"]);
  expect([started.backend, started.text]).toEqual([
    "webgl2",
    "WebGL2 (WebGPU did not start)",
  ]);
});

test("when the WebGL2 start fails too, the error reaches the caller", async () => {
  const { calls, make } = fakeMake(["webgpu", "webgl2"]);
  await expect(startRenderer(canvas, null, make, has(true))).rejects.toThrow(
    "no webgl2 device",
  );
  expect(calls).toEqual(["webgpu", "webgl2"]);
});

test("the page says in words that the view did not start", () => {
  expect(failureText(new Error("no webgl2 device"))).toBe(
    "The 3-D view did not start: no webgl2 device",
  );
  expect(failureText("lost")).toBe("The 3-D view did not start: lost");
});

/** A `navigator.gpu` whose requests give `answers` in turn (an Error is thrown); it records
 *  the count of the requests. */
function fakeGpu(...answers: unknown[]) {
  const gpu = {
    calls: 0,
    async requestAdapter(): Promise<unknown> {
      const answer = answers[Math.min(gpu.calls, answers.length - 1)];
      gpu.calls += 1;
      if (answer instanceof Error) throw answer;
      return answer;
    },
  };
  return gpu;
}

const ADAPTER = { info: { vendor: "nvidia" } };

test("a null at the first request gets a second request", async () => {
  const late = fakeGpu(null, ADAPTER);
  expect(await browserHasWebGpu(late)).toBe(true);
  expect(late.calls).toBe(2);
  const never = fakeGpu(null, null);
  expect(await browserHasWebGpu(never)).toBe(false);
  expect(never.calls).toBe(2);
});

test("an adapter at the first request gives true with one request", async () => {
  const gpu = fakeGpu(ADAPTER);
  expect(await browserHasWebGpu(gpu)).toBe(true);
  expect(gpu.calls).toBe(1);
});

test("a request that throws, or no navigator.gpu, gives false", async () => {
  const gpu = fakeGpu(new Error("no GPU process"));
  expect(await browserHasWebGpu(gpu)).toBe(false);
  expect(gpu.calls).toBe(1); // a throw is not a null: no second request
  expect(await browserHasWebGpu(undefined)).toBe(false);
});

// Review Focus 4: each browser with no WebGPU starts on WebGL2 with the text of the reason.
for (const [name, gpu] of [
  ["no navigator.gpu", () => undefined],
  ["an adapter that is null two times", () => fakeGpu(null, null)],
  ["a request that throws", () => fakeGpu(new Error("no GPU process"))],
] as const) {
  test(`WebGL2 with the text of the reason for ${name}`, async () => {
    const { calls, make } = fakeMake();
    const started = await startRenderer(canvas, null, make, () =>
      browserHasWebGpu(gpu()),
    );
    expect(calls).toEqual(["webgl2"]);
    expect([started.backend, started.text]).toEqual([
      "webgl2",
      "WebGL2 (this browser has no WebGPU)",
    ]);
  });
}
