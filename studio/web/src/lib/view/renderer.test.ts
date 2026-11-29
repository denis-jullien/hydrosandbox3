import { expect, test } from "vitest";
import { chooseBackend } from "./renderer";

test("the page parameter wins, then WebGPU when the browser has it", () => {
  expect(chooseBackend("webgl2", true)).toBe("webgl2");
  expect(chooseBackend(null, true)).toBe("webgpu");
  expect(chooseBackend(null, false)).toBe("webgl2"); // Review Focus 4
  expect(chooseBackend("webgpu", false)).toBe("webgl2");
});
