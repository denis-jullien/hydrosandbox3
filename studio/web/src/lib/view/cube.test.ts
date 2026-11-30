import { describe, expect, test } from "vitest";
import { Vector3 } from "three/webgpu";
import {
  basis,
  distance,
  preset,
  START_VIEW,
  type PresetName,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import {
  axisEndOf,
  coversMayChange,
  CUBE_SIZE_PX,
  cubeRect,
  faceOnScreen,
  FACE_WORDS,
  fitAreaOf,
  viewOfPose,
  type AxisEnd,
  type GizmoPose,
} from "./cube.ts";

// The poses that the cube gives for a click on a face, in world axes (x forward, y port, z up),
// with `frontDirection` = -x and the up +z. The values of z, nz and nx are those of the log of
// the trial (view-cube-spike/logs/pose-2.log, `end`): the cube tilts its pole views by 1e-4 rad
// to -x. The log has no x, ny and y: their poses are the axis directions, with the up +z.
const TILT = 1e-4;
const POSES: Record<AxisEnd, Vec3> = {
  z: [-Math.sin(TILT), 0, Math.cos(TILT)],
  nz: [-Math.sin(TILT), 0, -Math.cos(TILT)],
  x: [1, 0, 0],
  nx: [-1, 0, 0],
  y: [0, 1, 0],
  ny: [0, -1, 0],
};
const poseOf = (direction: Vec3): GizmoPose => ({
  direction: new Vector3(...direction),
  up: new Vector3(0, 0, 1),
});

/** A view that is not a preset: a target off the origin, the orthographic camera or not, the
 *  target off the centre of the window. */
const viewWith = (ortho: boolean): ViewState => ({
  ...START_VIEW,
  position: [2.5, 1.5, 3],
  target: [0.4, -0.2, 0.1],
  ortho,
  orthoHeight: 2.2,
  targetAt: [0.43, 0.56],
});

const expectClose = (a: Vec3, b: Vec3, tolerance = 1e-6) => {
  for (const k of [0, 1, 2])
    expect(Math.abs(a[k] - b[k])).toBeLessThan(tolerance);
};
const finite = (v: Vec3) => v.every((c) => Number.isFinite(c));

describe("viewOfPose", () => {
  const faces: [PresetName, AxisEnd][] = [
    ["top", "z"],
    ["side", "ny"],
    ["front", "x"],
    ["back", "nx"],
  ];
  for (const [name, end] of faces)
    test(`the face ${end} gives the camera of the button ${name}`, () => {
      for (const ortho of [false, true]) {
        const view = viewWith(ortho);
        const ours = viewOfPose(poseOf(POSES[end]), view);
        const button = preset(name, view);
        const a = basis(ours);
        const b = basis(button);
        expectClose(a.right, b.right);
        expectClose(a.up, b.up);
        expectClose(a.forward, b.forward);
        expect(ours.target).toEqual(view.target);
        expect(distance(ours)).toBeCloseTo(distance(view), 9);
        expect(ours.ortho).toBe(ortho);
        expect(ours.orthoHeight).toBe(view.orthoHeight);
        expect(ours.targetAt).toEqual(view.targetAt);
        expect(ours.up).toEqual([0, 0, 1]);
      }
    });

  test("the face y (Port) looks along -y; the face nz (Bottom) looks up along +z; each basis is finite", () => {
    const view = viewWith(false);
    const port = basis(viewOfPose(poseOf(POSES.y), view));
    expectClose(port.forward, [0, -1, 0]);
    const bottom = basis(viewOfPose(poseOf(POSES.nz), view));
    expect(bottom.forward[2]).toBeGreaterThan(0.9999);
    for (const b of [port, bottom])
      for (const v of [b.right, b.up, b.forward]) expect(finite(v)).toBe(true);
  });

  test("a pose exactly on the vertical gets the tilt of the Top view: a finite basis, the bow up on the screen", () => {
    const view = viewWith(false);
    const top = viewOfPose(poseOf([0, 0, 1]), view);
    const b = basis(top);
    for (const v of [b.right, b.up, b.forward]) expect(finite(v)).toBe(true);
    expectClose(b.forward, basis(preset("top", view)).forward);
    expect(b.up[0]).toBeGreaterThan(0.9999); // the bow (+x) up on the screen
    const bottom = basis(viewOfPose(poseOf([0, 0, -1]), view));
    for (const v of [bottom.right, bottom.up, bottom.forward])
      expect(finite(v)).toBe(true);
    expect(bottom.forward[2]).toBeGreaterThan(0.9999);
  });
});

test("the 3/4 view of the bar is the corner Top, Bow, Stbd of the cube", () => {
  const view = preset("three_quarter", viewWith(false));
  const back = basis(view).forward.map((c) => -c) as unknown as Vec3;
  expectClose(back, [1 / Math.sqrt(3), -1 / Math.sqrt(3), 1 / Math.sqrt(3)]);
});

test("FACE_WORDS has six different words, one for each axis end", () => {
  expect(Object.keys(FACE_WORDS).sort()).toEqual(
    ["nx", "ny", "nz", "x", "y", "z"].sort(),
  );
  expect(new Set(Object.values(FACE_WORDS)).size).toBe(6);
  expect(FACE_WORDS).toEqual({
    z: "Top",
    nz: "Bottom",
    x: "Bow",
    nx: "Stern",
    y: "Port",
    ny: "Stbd",
  });
});

test("the cube is at the top right of the free area, 8 px from its edges", () => {
  expect(CUBE_SIZE_PX).toBe(128);
  expect(cubeRect({ x: 320, y: 48, w: 900, h: 700 })).toEqual({
    x: 320 + 900 - 8 - 128,
    y: 48 + 8,
    w: 128,
    h: 128,
  });
});

test("the fit area is the free area out of the shown cube: the larger of the strip at its left and the strip under it; with the cube hidden, the whole free area", () => {
  const free = { x: 268, y: 136, w: 1012, h: 544 };
  // left of the cube: 876 x 544; under it: 1012 x 408
  expect(fitAreaOf(free, true)).toEqual({ x: 268, y: 136, w: 876, h: 544 });
  const tall = { x: 0, y: 0, w: 600, h: 900 };
  // left: 464 x 900; under: 600 x 764
  expect(fitAreaOf(tall, true)).toEqual({ x: 0, y: 136, w: 600, h: 764 });
  expect(fitAreaOf(free, false)).toEqual(free);
});

describe("the changes of the page that can move the free area", () => {
  /** A page: a card with text, a bar of the view, the axes marker with its drawing, a mark
   *  label beside the view, and the area of the cube. */
  const page = () => {
    document.body.innerHTML = `
      <div id="app">
        <section data-card><p id="text">a</p></section>
        <nav data-covers id="bar"><button>Top</button></nav>
        <div data-covers id="marker"><svg id="arrows"><line /></svg></div>
        <div id="labels"><span id="label" style="left: 1px">1 kg</span></div>
        <div id="cube"><div id="gizmo"></div></div>
      </div>`;
    const at = (id: string) => document.getElementById(id)!;
    return { at, still: [at("marker"), at("cube")] };
  };
  const record = (
    type: "attributes" | "childList",
    target: Node,
    added: Node[] = [],
    removed: Node[] = [],
  ) => ({ type, target, addedNodes: added, removedNodes: removed });

  test("a change in a card, a card that comes or goes, and a change of a container of the cards count", () => {
    const { at, still } = page();
    expect(coversMayChange(record("childList", at("text")), still)).toBe(true);
    expect(
      coversMayChange(record("attributes", at("app")), still), // a class of a container
    ).toBe(true);
    const card = document.createElement("section");
    card.dataset.card = "";
    expect(coversMayChange(record("childList", at("app"), [card]), still)).toBe(
      true,
    );
    expect(
      coversMayChange(record("childList", at("app"), [], [card]), still),
    ).toBe(true);
    // the marker itself is hidden or shown (F9)
    expect(coversMayChange(record("attributes", at("marker")), still)).toBe(
      true,
    );
  });

  test("the drawing of the axes marker, a mark label and the cube itself do not count", () => {
    const { at, still } = page();
    expect(coversMayChange(record("childList", at("arrows")), still)).toBe(
      false,
    );
    expect(coversMayChange(record("attributes", at("label")), still)).toBe(
      false,
    );
    const label = document.createElement("span");
    expect(
      coversMayChange(record("childList", at("labels"), [label]), still),
    ).toBe(false);
    expect(
      coversMayChange(record("childList", at("app"), [], [label]), still),
    ).toBe(false);
    expect(coversMayChange(record("attributes", at("gizmo")), still)).toBe(
      false,
    );
  });
});

describe("the face places on the screen", () => {
  const rect = { x: 1000, y: 100, w: CUBE_SIZE_PX, h: CUBE_SIZE_PX };
  const centre = { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };

  test("in the Top view the face z is at the centre of the cube; a face at the side or below is not in sight", () => {
    const top = preset("top", viewWith(false));
    const z = faceOnScreen("z", top, rect)!;
    expect(z.x).toBeCloseTo(centre.x, 1);
    expect(z.y).toBeCloseTo(centre.y, 1);
    for (const end of ["nz", "x", "nx", "y", "ny"] as const)
      expect(faceOnScreen(end, top, rect)).toBeNull();
  });

  test("in the 3/4 view Top is above the centre, Bow to the right and Stbd to the left; Stern, Port and Bottom are not in sight", () => {
    const q = preset("three_quarter", viewWith(false));
    const z = faceOnScreen("z", q, rect)!;
    const x = faceOnScreen("x", q, rect)!;
    const ny = faceOnScreen("ny", q, rect)!;
    expect(z.y).toBeLessThan(centre.y - 10);
    expect(x.x).toBeGreaterThan(centre.x + 10);
    expect(ny.x).toBeLessThan(centre.x - 10);
    for (const p of [z, x, ny]) {
      expect(p.x).toBeGreaterThan(rect.x);
      expect(p.x).toBeLessThan(rect.x + rect.w);
      expect(p.y).toBeGreaterThan(rect.y);
      expect(p.y).toBeLessThan(rect.y + rect.h);
    }
    for (const end of ["nx", "y", "nz"] as const)
      expect(faceOnScreen(end, q, rect)).toBeNull();
  });
});

test("the axis end of a direction of a face of the cube", () => {
  for (const [end, d] of Object.entries(POSES))
    expect(axisEndOf(new Vector3(...d))).toBe(end);
});
