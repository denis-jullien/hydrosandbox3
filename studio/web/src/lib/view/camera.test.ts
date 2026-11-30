import { describe, expect, test } from "vitest";
import {
  Box3,
  OrthographicCamera,
  PerspectiveCamera,
  Vector3,
} from "three/webgpu";
import {
  applyView,
  basis,
  clipPlanes,
  fit,
  freeArea,
  freeIn,
  preset,
  project,
  START_VIEW,
  targetAtCentre,
  withCamera,
  type Rect,
  type Vec3,
  type ViewState,
} from "./camera.ts";

// The points are in VIEW axes (the world of the stage): x forward, y port, z up. A body point
// (x, y, z) is the view point (x, -y, -z).
const body = (x: number, y: number, z: number): Vec3 => [x, -y, -z];

/** A box like the MiniPOC in view axes: 2.2 m long, 1.2 m wide, deck above, foils below. */
const box = new Box3(new Vector3(-1.2, -0.6, -0.9), new Vector3(1.0, 0.6, 0.4));
const win = { w: 1600, h: 900 };
const start: ViewState = preset("three_quarter", START_VIEW);

const corners = (b: Box3): Vec3[] =>
  [0, 1, 2, 3, 4, 5, 6, 7].map((k) => [
    k & 1 ? b.max.x : b.min.x,
    k & 2 ? b.max.y : b.min.y,
    k & 4 ? b.max.z : b.min.z,
  ]);
const center = (b: Box3): Vec3 => {
  const c = b.getCenter(new Vector3());
  return [c.x, c.y, c.z];
};
const inside = (p: { x: number; y: number }, r: Rect) =>
  p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h;

describe("fit", () => {
  test("after a fit the box is inside the free area and centred in it", () => {
    for (const ortho of [false, true]) {
      const free = { x: 320, y: 0, w: 900, h: 700 }; // a panel of 320 px at the left
      const view = fit(box, { ...start, ortho }, win, free);
      for (const corner of corners(box))
        expect(inside(project(corner, view, win), free)).toBe(true);
      const c = project(center(box), view, win);
      expect(c.x).toBeCloseTo(free.x + free.w / 2, 0);
      expect(c.y).toBeCloseTo(free.y + free.h / 2, 0);
    }
  });

  test("a fit with more points holds the box and each point, with the centre of all of them at the centre of the free area; it is nearer than the fit of the box of all", () => {
    // the lofts of the catamaran of the guide, and the three rings of 0.4 m about its centre
    // of gravity (the origin), one about each axis: they go 0.35 m over the lofts
    const box = new Box3(
      new Vector3(-0.84, -0.53, -0.42),
      new Vector3(0.02, 0.53, -0.05),
    );
    const ring: Vec3[] = [0, 1, 2].flatMap((axis) =>
      Array.from({ length: 24 }, (_, k): Vec3 => {
        const a = (2 * Math.PI * k) / 24;
        const p: [number, number, number] = [0, 0, 0];
        p[(axis + 1) % 3] = 0.4 * Math.cos(a);
        p[(axis + 2) % 3] = 0.4 * Math.sin(a);
        return p;
      }),
    );
    const all = box.clone();
    for (const p of ring) all.expandByPoint(new Vector3(...p));
    const free = { x: 620, y: 150, w: 900, h: 700 };
    for (const ortho of [false, true]) {
      const view = fit(box, { ...start, ortho }, win, free, ring);
      for (const point of [...corners(box), ...ring])
        expect(inside(project(point, view, win), free)).toBe(true);
      const c = project(center(all), view, win);
      expect(c.x).toBeCloseTo(free.x + free.w / 2, 0);
      expect(c.y).toBeCloseTo(free.y + free.h / 2, 0);
      // the corners of the box of all are not held: the craft is larger on the screen
      const loose = fit(all, { ...start, ortho }, win, free);
      const span = (v: ViewState) => {
        const a = project(corners(box)[0], v, win);
        const b = project(corners(box)[7], v, win);
        return Math.hypot(b.x - a.x, b.y - a.y);
      };
      expect(span(view)).toBeGreaterThan(1.1 * span(loose));
      // no point: the same view as with no argument
      expect(fit(box, { ...start, ortho }, win, free, [])).toEqual(
        fit(box, { ...start, ortho }, win, free),
      );
    }
    // only points (no part is shown): they are held, and one point counts as 0.1 m
    const only = fit(new Box3(), start, win, free, ring);
    for (const point of ring)
      expect(inside(project(point, only, win), free)).toBe(true);
    const one = fit(new Box3(), start, win, free, [[1, 2, 3]]);
    expect(one).toEqual(
      fit(
        new Box3(new Vector3(1, 2, 3), new Vector3(1, 2, 3)),
        start,
        win,
        free,
      ),
    );
    expect(fit(new Box3(), start, win, free, [])).toBe(start);
  });

  test("the margin is 5 % of the free area and the fit is tight", () => {
    for (const ortho of [false, true]) {
      for (const name of ["top", "side", "three_quarter"] as const) {
        const free = { x: 320, y: 40, w: 900, h: 700 };
        const view = fit(box, preset(name, { ...start, ortho }), win, free);
        // the largest distance of a corner from the centre, as a fraction of the half size
        let most = 0;
        for (const corner of corners(box)) {
          const p = project(corner, view, win);
          const fx = Math.abs(p.x - (free.x + free.w / 2)) / (free.w / 2);
          const fy = Math.abs(p.y - (free.y + free.h / 2)) / (free.h / 2);
          most = Math.max(most, fx, fy);
        }
        expect(most).toBeCloseTo(0.9, 6); // 5 % of the width (height) on each side
      }
    }
  });

  test("a fit keeps the direction of the view and puts the target at the centre of the box", () => {
    const view = fit(box, start, win, { x: 0, y: 0, ...win });
    expect(view.target).toEqual(center(box));
    const before = direction(start);
    const after = direction(view);
    for (const k of [0, 1, 2]) expect(after[k]).toBeCloseTo(before[k], 9);
  });

  test("a fit of an empty box does not change the view", () => {
    expect(fit(new Box3(), start, win, { x: 0, y: 0, ...win })).toEqual(start);
  });
});

/** The unit vector from the target to the camera. */
function direction(view: ViewState): Vec3 {
  const d = new Vector3(...view.position).sub(new Vector3(...view.target));
  d.normalize();
  return [d.x, d.y, d.z];
}

describe("presets", () => {
  const bow = body(1, 0, 0);
  const stern = body(-1, 0, 0);
  const deck = body(0, 0, -0.3);
  const foil = body(0, 0, 0.8); // below: +z body
  const starboard = body(0, 0.5, 0);
  const port = body(0, -0.5, 0);
  const at = (name: Parameters<typeof preset>[0], ortho = false) => {
    const view = fit(box, preset(name, { ...start, ortho }), win, {
      x: 0,
      y: 0,
      ...win,
    });
    return (p: Vec3) => project(p, view, win);
  };

  test("top looks down with the bow up; side has z up and the bow to the right", () => {
    for (const ortho of [false, true]) {
      const top = at("top", ortho);
      expect(top(bow).y).toBeLessThan(top(stern).y - 100); // the bow is up on the screen
      expect(top(starboard).x).toBeGreaterThan(top(port).x + 100); // starboard to the right
      const side = at("side", ortho);
      expect(side(bow).x).toBeGreaterThan(side(stern).x + 100); // the bow to the right
      expect(side(foil).y).toBeGreaterThan(side(deck).y + 100); // the foils below the deck
    }
  });

  test("top looks along +z body: the camera is above the target", () => {
    const view = preset("top", start);
    const d = direction(view);
    expect(d[2]).toBeGreaterThan(0.9999); // above, in view axes (z up)
  });

  test("front looks from ahead, back from astern, both with z up", () => {
    const front = at("front");
    expect(front(foil).y).toBeGreaterThan(front(deck).y + 100);
    expect(front(starboard).x).toBeLessThan(front(port).x - 100); // seen from ahead
    expect(direction(preset("front", start))[0]).toBeCloseTo(1, 9);
    const back = at("back");
    expect(back(foil).y).toBeGreaterThan(back(deck).y + 100);
    expect(back(starboard).x).toBeGreaterThan(back(port).x + 100); // seen from astern
    expect(direction(preset("back", start))[0]).toBeCloseTo(-1, 9);
  });

  test("three_quarter looks from ahead, starboard and above, with z up", () => {
    const d = direction(preset("three_quarter", START_VIEW));
    expect(d[0]).toBeGreaterThan(0.3); // ahead
    expect(d[1]).toBeLessThan(-0.3); // starboard (-y in view axes)
    expect(d[2]).toBeGreaterThan(0.3); // above
    const q = at("three_quarter");
    expect(q(foil).y).toBeGreaterThan(q(deck).y + 100);
  });

  test("three_quarter is the corner (1, -1, 1) / sqrt(3); the start view looks from it at the origin", () => {
    const corner = [1, -1, 1].map((c) => c / Math.sqrt(3));
    const d = direction(preset("three_quarter", start));
    for (const k of [0, 1, 2]) expect(d[k]).toBeCloseTo(corner[k], 12);
    expect(START_VIEW.target).toEqual([0, 0, 0]);
    const s = direction(START_VIEW);
    for (const k of [0, 1, 2]) expect(s[k]).toBeCloseTo(corner[k], 12);
    expect(distanceOf(START_VIEW)).toBeCloseTo(Math.hypot(3.9, 4.68, 2.73), 9);
  });

  test("the target of a preset goes to the centre of the free area", () => {
    expect(targetAtCentre({ x: 320, y: 40, w: 900, h: 700 }, win)).toEqual([
      (320 + 450) / 1600,
      (40 + 350) / 900,
    ]);
    // a window with no size: the middle
    expect(targetAtCentre({ x: 0, y: 0, w: 0, h: 0 }, { w: 0, h: 0 })).toEqual([
      0.5, 0.5,
    ]);
  });

  test("a preset keeps the target, the distance, the camera and the up vector", () => {
    const view = {
      ...start,
      position: [5, -6, 4] as Vec3,
      target: [1, 0, 0] as Vec3,
    };
    const top = preset("top", view);
    expect(top.target).toEqual(view.target);
    expect(top.up).toEqual([0, 0, 1]);
    const length = (v: ViewState) =>
      new Vector3(...v.position).distanceTo(new Vector3(...v.target));
    expect(length(top)).toBeCloseTo(length(view), 9);
  });
});

describe("the switch of the camera", () => {
  test("a switch from perspective to orthographic keeps the size of the target on the screen", () => {
    const view = fit(box, start, win, { x: 320, y: 0, w: 1280, h: 900 });
    const size = (v: ViewState) => {
      // a short bar at the target along the up of the screen, 1 mm long
      const t = v.target;
      const u = basis(v).up;
      const a = project(
        [t[0] - 5e-4 * u[0], t[1] - 5e-4 * u[1], t[2] - 5e-4 * u[2]],
        v,
        win,
      );
      const b = project(
        [t[0] + 5e-4 * u[0], t[1] + 5e-4 * u[1], t[2] + 5e-4 * u[2]],
        v,
        win,
      );
      return Math.hypot(a.x - b.x, a.y - b.y);
    };
    const ortho = withCamera(view, true);
    expect(ortho.ortho).toBe(true);
    expect(size(ortho) / size(view)).toBeCloseTo(1, 6);
    const back = withCamera(ortho, false);
    expect(back.ortho).toBe(false);
    expect(size(back) / size(view)).toBeCloseTo(1, 6);
    const a = project(ortho.target, ortho, win);
    const b = project(view.target, view, win);
    expect(a.x).toBeCloseTo(b.x, 6);
    expect(a.y).toBeCloseTo(b.y, 6);
  });
});

describe("the cameras of three.js", () => {
  test("a camera set from a view state draws each point where project says", () => {
    const views = [
      fit(box, start, win, { x: 320, y: 50, w: 900, h: 700 }),
      fit(box, preset("side", start), win, { x: 0, y: 0, w: 1300, h: 900 }),
    ];
    for (const base of views) {
      for (const ortho of [false, true]) {
        const view = withCamera(base, ortho);
        const camera = ortho
          ? new OrthographicCamera()
          : new PerspectiveCamera();
        applyView(camera, view, win);
        for (const point of [...corners(box), center(box)]) {
          const ndc = new Vector3(...point).project(camera);
          const three = {
            x: ((ndc.x + 1) / 2) * win.w,
            y: ((1 - ndc.y) / 2) * win.h,
          };
          const ours = project(point, view, win);
          expect(Math.abs(three.x - ours.x)).toBeLessThan(0.5);
          expect(Math.abs(three.y - ours.y)).toBeLessThan(0.5);
          expect(ndc.z).toBeGreaterThan(-1); // between the near and the far planes
          expect(ndc.z).toBeLessThan(1);
        }
      }
    }
  });

  test("the near and far planes follow the distance to the target", () => {
    for (const distance of [0.5, 4, 60]) {
      const view = {
        ...start,
        position: [distance, 0, 0] as Vec3,
        target: [0, 0, 0] as Vec3,
      };
      const { near, far } = clipPlanes(view);
      expect(near).toBeCloseTo(distance / 100, 9);
      expect(far).toBeCloseTo(distance * 100, 9);
      // orthographic: +-100 times the larger of the distance and the height of the view
      const o = clipPlanes({ ...view, ortho: true, orthoHeight: distance / 2 });
      expect(o.near).toBeCloseTo(-distance * 100, 9);
      expect(o.far).toBeCloseTo(distance * 100, 9);
      const tall = clipPlanes({
        ...view,
        ortho: true,
        orthoHeight: distance * 3,
      });
      expect(tall.far).toBeCloseTo(distance * 300, 9);
    }
  });
});

describe("the free area", () => {
  test("the free area of a window with a left and a right panel is the band between them", () => {
    const panels = [
      { x: 8, y: 8, w: 312, h: 884 }, // the tree
      { x: 1290, y: 60, w: 302, h: 500 }, // the inspector
    ];
    expect(freeArea(win, panels)).toEqual({ x: 320, y: 0, w: 970, h: 900 });
  });

  test("the free area out of the view cube is the larger of the strip at its left and the strip under it, inside the free area", () => {
    const free = { x: 320, y: 40, w: 900, h: 700 };
    const cube = { x: 320 + 900 - 136, y: 48, w: 128, h: 128 };
    // left: 764 x 700; under: 900 x 564
    expect(freeIn(free, [cube])).toEqual({ x: 320, y: 40, w: 764, h: 700 });
    const wide = { x: 0, y: 100, w: 1600, h: 400 };
    const corner = { x: 1600 - 136, y: 108, w: 128, h: 128 };
    // left: 1464 x 400; under: 1600 x 264
    expect(freeIn(wide, [corner])).toEqual({ x: 0, y: 100, w: 1464, h: 400 });
    // a cover that is not in the area: the whole area
    expect(freeIn(free, [{ x: 0, y: 0, w: 100, h: 100 }])).toEqual(free);
  });

  test("with no panel the free area is the whole window", () => {
    expect(freeArea(win, [])).toEqual({ x: 0, y: 0, w: 1600, h: 900 });
  });

  test("a panel at the foot gives the area above it when that is larger", () => {
    expect(freeArea(win, [{ x: 0, y: 700, w: 1600, h: 200 }])).toEqual({
      x: 0,
      y: 0,
      w: 1600,
      h: 700,
    });
  });

  test("a part of a panel outside the window does not count, and a window full of panels is free", () => {
    expect(freeArea(win, [{ x: -100, y: -100, w: 400, h: 2000 }])).toEqual({
      x: 300,
      y: 0,
      w: 1300,
      h: 900,
    });
    expect(freeArea(win, [{ x: 0, y: 0, w: 1600, h: 900 }])).toEqual({
      x: 0,
      y: 0,
      w: 1600,
      h: 900,
    });
  });
});

describe("the guards of the fit", () => {
  test("a free area with no width or no height does not change the view", () => {
    for (const free of [
      { x: 100, y: 0, w: 0, h: 900 },
      { x: 0, y: 100, w: 1600, h: 0 },
      { x: 0, y: 0, w: -5, h: 900 },
    ]) {
      for (const ortho of [false, true]) {
        const view = { ...start, ortho };
        expect(fit(box, view, win, free)).toEqual(view);
      }
    }
  });

  test("a point or a flat box is shown as a box of 0.1 m at least", () => {
    const point = new Box3(new Vector3(1, 2, 3), new Vector3(1, 2, 3));
    const flat = new Box3(new Vector3(-1, -1, 0), new Vector3(1, 1, 0));
    const cube = new Box3(
      new Vector3(0.95, 1.95, 2.95),
      new Vector3(1.05, 2.05, 3.05),
    );
    for (const ortho of [false, true]) {
      const free = { x: 0, y: 0, ...win };
      const p = fit(point, { ...start, ortho }, win, free);
      expect(p.target).toEqual([1, 2, 3]);
      // the same view as a cube of 0.1 m at the same place
      const c = fit(cube, { ...start, ortho }, win, free);
      expect(p.orthoHeight).toBeCloseTo(c.orthoHeight, 9);
      expect(distanceOf(p)).toBeCloseTo(distanceOf(c), 9);
      expect(p.orthoHeight).toBeGreaterThan(0.1);
      // a flat box seen on its edge (side view): its thickness is taken as 0.1 m
      const edge = fit(flat, preset("side", { ...start, ortho }), win, free);
      expect(Number.isFinite(edge.orthoHeight)).toBe(true);
      expect(distanceOf(edge)).toBeGreaterThan(0.1);
      for (const corner of corners(flat))
        expect(inside(project(corner, edge, win), free)).toBe(true);
    }
  });
});

const distanceOf = (v: ViewState) =>
  new Vector3(...v.position).distanceTo(new Vector3(...v.target));
