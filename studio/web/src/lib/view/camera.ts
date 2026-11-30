// The camera of the 3-D view as a value: the view state, the five views, the fit of a box in
// the free area of the window, the switch between the perspective and the orthographic camera,
// and the screen place of a point. The functions are pure; `applyView` sets a camera of three.js
// from a view state, and the stage uses it.
//
// Axes. All points here are in VIEW axes, the world of the stage: x forward, y to port, z up.
// The root of the stage turns the body axes (+x forward, +y starboard, +z down) by half a turn
// about x, so a body point (x, y, z) is the view point (x, -y, -z).
//
// The free area. The panels cover parts of the window. The centre of a fitted box must be at
// the centre of the free rectangle, not of the window. We do this with a view offset: the
// camera looks at its target, and the picture moves on the screen so that the target is at
// `targetAt` (fractions of the width and the height of the window, from its top left corner).
// Thus the orbit centre (the target) stays on the craft, and the craft does not swing across
// the screen when the person turns the view. `applyView` gives the offset to the camera with
// `setViewOffset`, and `project` uses the same rule.
//
// Up. The up vector is always +z of the view (z up). The top view looks down at a very small
// angle (1e-4 rad) from the vertical, aft of the target: thus the bow is up on the screen and
// the orbit controls, which turn about the up vector, keep z up.
//
// Near and far. The planes follow the distance d from the camera to the target. Perspective:
// near = d / 100, far = 100 d. The ratio far / near is 1e4: with a depth buffer of 24 bits the
// depth step at the target is about d * 6e-6 m (0.02 mm for a 2 m craft seen from 4 m), and a
// craft of 30 m is inside the far plane from d = 0.3 m. Orthographic: the depth is linear, so
// near = -100 R and far = 100 R, with R = max(d, orthoHeight): the craft is drawn also when the
// camera is in it, and the depth step is 200 R / 2^24.
import {
  Box3,
  OrthographicCamera,
  PerspectiveCamera,
  Vector3,
} from "three/webgpu";

export type Vec3 = readonly [number, number, number];
export type Size = { w: number; h: number };
/** A rectangle of the window in CSS pixels; y is down. */
export type Rect = { x: number; y: number; w: number; h: number };

export type ViewState = {
  /** The camera, in view axes, metres. */
  position: Vec3;
  /** The point the camera looks at, and the orbit centre. */
  target: Vec3;
  /** Always [0, 0, 1] (z up). */
  up: Vec3;
  /** True: the orthographic camera; false: the perspective camera. */
  ortho: boolean;
  /** The vertical field of view of the perspective camera, degrees. */
  fovDeg: number;
  /** The height of the view volume of the orthographic camera, metres. */
  orthoHeight: number;
  /** The place of the target on the screen, as fractions of the width and the height of the
   *  window from its top left corner. [0.5, 0.5] is the middle of the window. */
  targetAt: readonly [number, number];
};

export type PresetName = "top" | "side" | "front" | "back" | "three_quarter";

/** The margin of a fit: 5 % of the width (height) of the free area on each side. */
const MARGIN = 0.05;
/** The smallest size of a fitted box along each axis, metres: a point or a flat box is shown
 *  as if it had this size, so that the view stays useful. */
const MIN_EXTENT = 0.1;
/** The angle from the vertical of the top view, radians. */
export const TOP_TILT = 1e-4;

/** For each view, the direction from the target to the camera, in view axes. */
const DIRECTIONS: Record<PresetName, Vec3> = {
  top: [-Math.sin(TOP_TILT), 0, Math.cos(TOP_TILT)], // above, a very small angle aft
  side: [0, -1, 0], // starboard (+y body is -y view)
  front: [1, 0, 0], // ahead
  back: [-1, 0, 0], // astern
  // ahead, starboard and above: the corner Top, Bow, Stbd of the view cube (cube.ts)
  three_quarter: normalize([1, -1, 1]),
};

/** The distance of the camera from the origin before the first craft, metres. */
const START_DISTANCE = Math.hypot(3.9, 4.68, 2.73); // 6.68 m

/** The view before the first craft: the three-quarter view of the origin. */
export const START_VIEW: ViewState = {
  position: scale(DIRECTIONS.three_quarter, START_DISTANCE),
  target: [0, 0, 0],
  up: [0, 0, 1],
  ortho: false,
  fovDeg: 45,
  orthoHeight: 3,
  targetAt: [0.5, 0.5],
};

/** The same view state, seen from the direction of `name`; target, distance and camera stay. */
export function preset(name: PresetName, view: ViewState): ViewState {
  const d = distance(view) || 1;
  const position = add(view.target, scale(DIRECTIONS[name], d));
  return { ...view, position, up: [0, 0, 1] };
}

/**
 * The view that shows all of `box` (view axes) in the rectangle `free` of the window: the
 * eight corners are inside `free` with a margin of 5 % of its width and height on each side,
 * and the centre of the box is at the centre of `free`. The direction of the view stays.
 * Each side of the box counts as 0.1 m at least (MIN_EXTENT). An empty box, or a free area or
 * a window with no width or no height, gives `view`.
 *
 * `points` (view axes): more points that the view must hold (the points of the shown mass
 * marks: boxes.ts, `shownPoints`). A ring is held by its points, not by the corners of its
 * box, so the craft is not smaller on the screen than it must be. With points, the centre of
 * the box of the box and the points is at the centre of `free`, and all of them count as
 * 0.1 m at least on each side.
 */
export function fit(
  box: Box3,
  view: ViewState,
  window: Size,
  free: Rect,
  points: readonly Vec3[] = [],
): ViewState {
  const all = box.clone();
  for (const p of points) all.expandByPoint(new Vector3(...p));
  if (all.isEmpty()) return view;
  if (!(free.w > 0 && free.h > 0 && window.w > 0 && window.h > 0)) return view;
  const c = all.getCenter(new Vector3());
  const grown = all.clone();
  const least = new Box3(c.clone(), c.clone()).expandByScalar(MIN_EXTENT / 2);
  for (const axis of ["x", "y", "z"] as const) {
    if (grown.max[axis] - grown.min[axis] >= MIN_EXTENT) continue;
    grown.min[axis] = least.min[axis];
    grown.max[axis] = least.max[axis];
  }
  // with no more point: the corners of the grown box. Else the corners of the box, the
  // points, and the corners of the least box about the centre
  const held =
    points.length === 0
      ? cornersOf(grown)
      : [
          ...(box.isEmpty() ? [] : cornersOf(box)),
          ...points,
          ...cornersOf(least),
        ];
  const target: Vec3 = [c.x, c.y, c.z];
  const back = direction(view);
  const { right, up } = basis({ ...view, target, position: add(target, back) });
  const hx = free.w * (0.5 - MARGIN);
  const hy = free.h * (0.5 - MARGIN);
  const size = grown.getSize(new Vector3()).length();
  const tan = Math.tan((view.fovDeg * Math.PI) / 360);
  const k = window.h / 2 / tan; // pixels for each unit of x / depth
  let ex = 0; // the largest |x| of a held point on the screen plane, metres
  let ey = 0;
  let d = 0; // the smallest perspective distance that holds each point
  let nearest = -Infinity; // the largest step of a point toward the camera
  for (const point of held) {
    const rel = sub(point, target);
    const x = Math.abs(dot(rel, right));
    const y = Math.abs(dot(rel, up));
    const a = dot(rel, back);
    ex = Math.max(ex, x);
    ey = Math.max(ey, y);
    nearest = Math.max(nearest, a);
    d = Math.max(d, a + (k * x) / hx, a + (k * y) / hy);
  }
  let orthoHeight: number;
  if (view.ortho) {
    const pixels = Math.min(hx / ex, hy / ey); // per metre; ex, ey > 0 (MIN_EXTENT)
    orthoHeight = window.h / pixels;
    d = orthoHeight / (2 * tan); // the distance that the switch to perspective gives
  } else {
    d = Math.max(d, nearest + 0.01 * size);
    orthoHeight = 2 * d * tan; // the height that the switch to orthographic gives
  }
  return {
    ...view,
    target,
    position: add(target, scale(back, d)),
    orthoHeight,
    targetAt: targetAtCentre(free, window),
  };
}

/** The `targetAt` of the centre of `free`: a fit and a preset put the target there. A window
 *  with no size gives the middle of the window. */
export function targetAtCentre(free: Rect, window: Size): [number, number] {
  if (!(window.w > 0 && window.h > 0)) return [0.5, 0.5];
  return [(free.x + free.w / 2) / window.w, (free.y + free.h / 2) / window.h];
}

/** The same view with the camera `ortho`. A point at the target keeps its size on the screen:
 *  orthoHeight = 2 d tan(fov / 2), with d the distance to the target. */
export function withCamera(view: ViewState, ortho: boolean): ViewState {
  if (view.ortho === ortho) return view;
  const tan = Math.tan((view.fovDeg * Math.PI) / 360);
  if (ortho) {
    return { ...view, ortho, orthoHeight: 2 * distance(view) * tan };
  }
  const d = view.orthoHeight / (2 * tan);
  return {
    ...view,
    ortho,
    position: add(view.target, scale(direction(view), d)),
  };
}

/**
 * The largest rectangle of the window that no panel covers. A part of a panel outside the
 * window does not count. When the panels cover all of the window, the whole window.
 */
export function freeArea(window: Size, panels: Rect[]): Rect {
  const covered = panels
    .map((p) => {
      const x = Math.max(0, p.x);
      const y = Math.max(0, p.y);
      return {
        x,
        y,
        w: Math.min(window.w, p.x + p.w) - x,
        h: Math.min(window.h, p.y + p.h) - y,
      };
    })
    .filter((p) => p.w > 0 && p.h > 0);
  const edges = (
    low: (p: Rect) => number,
    high: (p: Rect) => number,
    end: number,
  ) =>
    [...new Set([0, end, ...covered.map(low), ...covered.map(high)])].sort(
      (a, b) => a - b,
    );
  const xs = edges(
    (p) => p.x,
    (p) => p.x + p.w,
    window.w,
  );
  const ys = edges(
    (p) => p.y,
    (p) => p.y + p.h,
    window.h,
  );
  let best: Rect | null = null;
  let most = 0;
  for (let i = 0; i < xs.length; i++)
    for (let j = i + 1; j < xs.length; j++)
      for (let m = 0; m < ys.length; m++)
        for (let n = m + 1; n < ys.length; n++) {
          const r = { x: xs[i], y: ys[m], w: xs[j] - xs[i], h: ys[n] - ys[m] };
          if (r.w * r.h <= most) continue;
          const hit = covered.some(
            (p) =>
              p.x < r.x + r.w &&
              p.x + p.w > r.x &&
              p.y < r.y + r.h &&
              p.y + p.h > r.y,
          );
          if (hit) continue;
          best = r;
          most = r.w * r.h;
        }
  return best ?? { x: 0, y: 0, w: window.w, h: window.h };
}

/** The largest rectangle of `area` that no rectangle of `covers` covers: `freeArea` in
 *  `area` (the free area of the window out of the view cube, for a fit). */
export function freeIn(area: Rect, covers: Rect[]): Rect {
  const inside = covers.map((c) => ({
    ...c,
    x: c.x - area.x,
    y: c.y - area.y,
  }));
  const r = freeArea({ w: area.w, h: area.h }, inside);
  return { x: r.x + area.x, y: r.y + area.y, w: r.w, h: r.h };
}

/** The place in CSS pixels of the window (y down) of a point in view axes. */
export function project(
  point: Vec3,
  view: ViewState,
  window: Size,
): { x: number; y: number } {
  const { right, up, forward } = basis(view);
  const rel = sub(point, view.position);
  const x = dot(rel, right);
  const y = dot(rel, up);
  const cx = view.targetAt[0] * window.w;
  const cy = view.targetAt[1] * window.h;
  if (view.ortho) {
    const s = window.h / view.orthoHeight;
    return { x: cx + s * x, y: cy - s * y };
  }
  const k = window.h / 2 / Math.tan((view.fovDeg * Math.PI) / 360);
  const z = dot(rel, forward);
  return { x: cx + (k * x) / z, y: cy - (k * y) / z };
}

/** The size in metres of one CSS pixel of the window at `point` (view axes): the orthographic
 *  height over the window height, or for the perspective camera the same at the depth of the
 *  point. Zero for a point at or behind the camera plane. */
export function metresPerPixel(
  point: Vec3,
  view: ViewState,
  window: Size,
): number {
  if (window.h <= 0) return 0;
  if (view.ortho) return view.orthoHeight / window.h;
  const depth = dot(sub(point, view.position), basis(view).forward);
  if (depth <= 0) return 0;
  return (2 * depth * Math.tan((view.fovDeg * Math.PI) / 360)) / window.h;
}

/** The near and far planes of the camera of `view` (see the text at the top). */
export function clipPlanes(view: ViewState): { near: number; far: number } {
  const d = distance(view);
  if (view.ortho) {
    const r = Math.max(d, view.orthoHeight);
    return { near: -100 * r, far: 100 * r };
  }
  return { near: d / 100, far: d * 100 };
}

/** Set `camera` from `view` for a window (a canvas) of `window` CSS pixels. The stage uses it;
 *  `project` gives the same screen place as `Vector3.project` on this camera. */
export function applyView(
  camera: PerspectiveCamera | OrthographicCamera,
  view: ViewState,
  window: Size,
): void {
  const { near, far } = clipPlanes(view);
  camera.up.set(...view.up);
  camera.position.set(...view.position);
  camera.lookAt(...view.target);
  camera.near = near;
  camera.far = far;
  camera.zoom = 1;
  if (camera instanceof PerspectiveCamera) {
    camera.fov = view.fovDeg;
    camera.aspect = window.w / window.h;
  } else {
    const half = view.orthoHeight / 2;
    camera.top = half;
    camera.bottom = -half;
    camera.right = (half * window.w) / window.h;
    camera.left = -camera.right;
  }
  // the picture moves so that the target is at `targetAt`
  const offsetX = window.w / 2 - view.targetAt[0] * window.w;
  const offsetY = window.h / 2 - view.targetAt[1] * window.h;
  camera.setViewOffset(
    window.w,
    window.h,
    offsetX,
    offsetY,
    window.w,
    window.h,
  );
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

/** The unit vectors of the screen in view axes: to the right, up, and from the camera to the
 *  target (forward). The rule of `Object3D.lookAt` of three.js. */
export function basis(view: ViewState): {
  right: Vec3;
  up: Vec3;
  forward: Vec3;
} {
  const forward = normalize(sub(view.target, view.position));
  const right = normalize(cross(forward, view.up));
  return { right, up: cross(right, forward), forward };
}

/** The distance from the camera to the target, metres. */
export function distance(view: ViewState): number {
  return Math.hypot(...sub(view.position, view.target));
}

/** The unit vector from the target to the camera; the three-quarter one when they are at the
 *  same point. */
function direction(view: ViewState): Vec3 {
  return distance(view) > 0
    ? normalize(sub(view.position, view.target))
    : DIRECTIONS.three_quarter;
}

function cornersOf(box: Box3): Vec3[] {
  const { min, max } = box;
  return [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [
    k & 1 ? max.x : min.x,
    k & 2 ? max.y : min.y,
    k & 4 ? max.z : min.z,
  ]);
}

function add(a: Vec3, b: Vec3): Vec3 {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}
function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}
function scale(a: Vec3, s: number): Vec3 {
  return [a[0] * s, a[1] * s, a[2] * s];
}
function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
function cross(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}
function normalize(a: Vec3): Vec3 {
  const n = Math.hypot(...a);
  return n > 0 ? scale(a, 1 / n) : a;
}
