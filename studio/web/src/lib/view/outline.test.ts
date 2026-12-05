import { expect, test } from "vitest";
import { drawn } from "#lib/testing/drawn.ts";
import { START_VIEW, type ViewState } from "./camera.ts";
import {
  bodyCamera,
  edgeTable,
  SelectionOutline,
  silhouetteSegments,
} from "./outline.ts";

/** A unit cube: 8 points, 12 triangles, each face wound out. */
function cube(): { points: Float32Array; triangles: Uint32Array } {
  const points = new Float32Array(
    [0, 1, 2, 3, 4, 5, 6, 7].flatMap((k) => [
      k & 1,
      (k >> 1) & 1,
      (k >> 2) & 1,
    ]),
  );
  // prettier-ignore
  const triangles = new Uint32Array([
    0, 2, 1, 1, 2, 3, // z = 0
    4, 5, 6, 5, 7, 6, // z = 1
    0, 1, 4, 1, 5, 4, // y = 0
    2, 6, 3, 3, 6, 7, // y = 1
    0, 4, 2, 2, 4, 6, // x = 0
    1, 3, 5, 3, 7, 5, // x = 1
  ]);
  return { points, triangles };
}

test("the edge table of a closed cube: 18 edges, each with two faces", () => {
  const { points, triangles } = cube();
  const table = edgeTable(points, triangles);
  expect(table.edges.length / 4).toBe(18); // 12 sides and 6 diagonals
  for (let e = 0; e < table.edges.length; e += 4)
    expect(table.edges[e + 3]).not.toBe(0xffffffff);
});

test("points at the same place are one point: a seam is not an edge of one face", () => {
  // two triangles of a square that do not share their points
  const points = new Float32Array([
    0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 1, 0,
  ]);
  const table = edgeTable(points, new Uint32Array([0, 1, 2, 3, 4, 5]));
  expect(table.edges.length / 4).toBe(5);
  // seen from above: the four sides are edges of one face; the diagonal is not drawn
  const segments = silhouetteSegments(table, {
    eye: [0.5, 0.5, -3],
    forward: [0, 0, 1],
    ortho: false,
  });
  expect(segments.length / 6).toBe(4);
});

test("the silhouette of a cube seen from a general direction is a hexagon of six edges", () => {
  const { points, triangles } = cube();
  const table = edgeTable(points, triangles);
  const forward: [number, number, number] = [-1, -2, -3].map(
    (v) => v / Math.hypot(1, 2, 3),
  ) as [number, number, number];
  const ortho = silhouetteSegments(table, {
    eye: [0, 0, 0],
    forward,
    ortho: true,
  });
  expect(ortho.length / 6).toBe(6);
  const perspective = silhouetteSegments(table, {
    eye: [10.5, 20.5, 30.5],
    forward,
    ortho: false,
  });
  expect(perspective.length / 6).toBe(6);
});

test("the camera in body axes: a view point (x, y, z) is the body point (x, -y, -z)", () => {
  const view: ViewState = {
    ...START_VIEW,
    position: [1, 2, 3],
    target: [1, 2, 0],
  };
  const camera = bodyCamera(view);
  expect(camera.eye).toEqual([1, -2, -3]);
  expect(camera.forward[2]).toBeCloseTo(1, 12); // the view looks down: +z of the body
});

test("the outline of a selected part: its station outlines and its silhouette; none after a clear", () => {
  const { view } = drawn("minipoc");
  const outline = new SelectionOutline();
  const lines = () =>
    outline.group.children.filter((l) => l.visible).map((l) => l.name);
  expect(outline.set(new Set(["rudder_port"]), view.parts)).toBe(true);
  expect(outline.set(new Set(["rudder_port"]), view.parts)).toBe(false); // no change
  outline.update(START_VIEW);
  expect(lines().sort()).toEqual([
    "selection casing",
    "selection casing",
    "selection selection",
    "selection selection",
  ]);
  expect(outline.set(new Set(), view.parts)).toBe(true);
  expect(lines()).toEqual([]);
  outline.dispose();
});
