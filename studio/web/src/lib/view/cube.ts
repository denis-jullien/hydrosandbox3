// The view cube: a cube at the top right of the free area of the view. It shows the turn of the
// camera, and a click or a drag on it turns the view. It is the ViewportGizmo of the package
// @taulabs/three-viewport-gizmo 3.0.0; no other file imports the package.
//
// Controlled mode: the cube writes no camera. Each pose of the cube goes through
// `stage.setView`, so the stage stays the one owner of the camera. A view that does not come
// from the cube (a button, a fit, an orbit) goes to the cube and stops a turn of the cube. Roll
// is off: the up of the view stays +z.
//
// Axes. The cube is in the world of the stage (view axes): x forward, y to port, z up. Its
// faces have the names of the world axis ends (FACE_WORDS). `frontDirection` is -x: for the
// package, "front" is the face at the foot of the screen in its top view, and our Top view has
// the bow up. With +x the word "Top" is upside down in our Top view.
//
// Draw on demand: the cube has no loop of its own. It draws over each frame of the stage
// (`afterDraw`), and its `invalidate` event asks the stage for a frame. The page loads its font
// faces before it makes the cube (start.ts): the cube asks for a frame at each font load.
//
// The place. The cube and the body axes under it (axes.ts, a triad) are in one area at the top
// right of the free area of the window, CUBE_MARGIN_PX from its edges (`cubeAreaRect`): the cube
// at the top of the area, the triad TRIAD_GAP_PX under it, centred. The area does not take the
// pointer; the cube and the triad do. The hover text of the area (the `title` of the axes of
// the tab, tab_scene.ts: `setAxes`) shows on both. The area is set again after a resize and
// after a change of the page that can move a card or a bar (`coversMayChange`), at most one
// time in each animation frame; a change inside the area (the triad is drawn again at each
// view) does not count. The area is not a cover for the cards; a
// label of a mark keeps off it while it shows (`labelCovers`). The fit area is the free area
// out of the area (`fitAreaOf`): a fit, a view button and a click on
// the cube put the target at its centre (drawing.ts). F9 hides the cube and the triad with the
// cards (`show`): then the cube is not drawn, takes no input, and the fit area is the whole
// free area.
import {
  ViewportGizmo,
  type GizmoOptions,
  type GizmoPose,
} from "@taulabs/three-viewport-gizmo";
import {
  basis,
  distance,
  freeIn,
  targetAtCentre,
  TOP_TILT,
  type Rect,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import {
  BodyTriad,
  TRIAD_SIZE_PX,
  triadLayout,
  type AxisColours,
  type TriadLine,
} from "./axes.ts";
import type { Stage } from "./stage.ts";
import { BODY_AXES, type Axes } from "./tab_scene.ts";

export type { GizmoPose };

/** The width and the height of the cube, CSS pixels. */
export const CUBE_SIZE_PX = 136;
/** The size of the word of a face that looks at the person, CSS pixels, and its weight. */
const WORD_PX = 18;
const WORD_WEIGHT = 600;
/** The most samples of the picture of a word along a slanted face (anisotropic filter): with
 *  one sample, the words of the faces that do not look at the person are grey and not sharp. */
const WORD_ANISOTROPY = 8;
/** The radius of the round edges and corners of the cube; the half width of a face is 1. A
 *  small radius leaves a wide flat face for the word, and the edges are a thin frame. */
const CUBE_RADIUS = 0.16;
/** The gap between the cube and the top and right edges of the free area, CSS pixels. */
export const CUBE_MARGIN_PX = 8;
/** The gap between the cube and the triad of the body axes under it, CSS pixels. */
export const TRIAD_GAP_PX = 4;
/** The place of the triad in the area of the cube, CSS pixels: centred under the cube,
 *  TRIAD_GAP_PX under it. */
const TRIAD_IN_AREA = {
  x: (CUBE_SIZE_PX - TRIAD_SIZE_PX) / 2,
  y: CUBE_SIZE_PX + TRIAD_GAP_PX,
};

/** The word on each face, by world axis end (view axes: x forward, y port, z up). */
export const FACE_WORDS = {
  z: "Top",
  nz: "Bottom",
  x: "Bow",
  nx: "Stern",
  y: "Port",
  ny: "Stbd",
} as const;
export type AxisEnd = keyof typeof FACE_WORDS;

/** The colours and the font of the cube: values of the tokens of theme.css. */
export type CubeLook = {
  face: string;
  text: string;
  hoverFace: string;
  hoverText: string;
  edge: string;
  hoverEdge: string;
  /** The CSS font family of the words. */
  font: string;
  /** The colours of the body axes of the triad. */
  axes: AxisColours;
};

/** The outward unit vector of each face, world axes. */
const NORMALS: Record<AxisEnd, Vec3> = {
  x: [1, 0, 0],
  nx: [-1, 0, 0],
  y: [0, 1, 0],
  ny: [0, -1, 0],
  z: [0, 0, 1],
  nz: [0, 0, -1],
};
/** A pose this near to the vertical has no screen up with the up +z: the tilt of the Top view
 *  replaces it. (The cube tilts its own pole views by 1e-4 rad: they stay as they are.) */
const POLE = 1e-7;
/** The camera of the cube, as the package sets it by default: a vertical field of 26 degrees,
 *  at 7 half-widths of the cube from its centre. `faceOnScreen` uses it. */
const CUBE_FIELD_RAD = (26 * Math.PI) / 180;
const CUBE_CAMERA = 7;
/** A face is in sight when the cosine of the angle between its normal and the line to the
 *  person is this or more (a face that is almost on edge is not). */
const IN_SIGHT = 0.25;

/** The view of a pose of the cube (world axes): the target, the distance, the camera kind and
 *  `targetAt` of `view` stay; the up is +z. */
export function viewOfPose(pose: GizmoPose, view: ViewState): ViewState {
  const d = distance(view) || 1;
  const { x, y, z } = pose.direction;
  const back: Vec3 =
    Math.hypot(x, y) < POLE
      ? [-Math.sin(TOP_TILT), 0, Math.sign(z) * Math.cos(TOP_TILT)]
      : [x, y, z];
  const t = view.target;
  return {
    ...view,
    up: [0, 0, 1],
    position: [t[0] + back[0] * d, t[1] + back[1] * d, t[2] + back[2] * d],
  };
}

/** The place of the area of the cube and the triad in the window, CSS pixels: the top right of
 *  `free`. */
export function cubeAreaRect(free: Rect): Rect {
  return {
    x: free.x + free.w - CUBE_MARGIN_PX - CUBE_SIZE_PX,
    y: free.y + CUBE_MARGIN_PX,
    w: CUBE_SIZE_PX,
    h: CUBE_SIZE_PX + TRIAD_GAP_PX + TRIAD_SIZE_PX,
  };
}

/** The place of the cube in the window: the top of its area. */
export function cubeRect(free: Rect): Rect {
  return { ...cubeAreaRect(free), h: CUBE_SIZE_PX };
}

/** The lines of the triad in the window (CSS pixels) and its box. */
export type TriadPlace = Record<"x" | "y" | "z", TriadLine> & { rect: Rect };

/** The place of the triad in the window: centred under the cube, TRIAD_GAP_PX under it. */
export function triadRect(free: Rect): Rect {
  const area = cubeAreaRect(free);
  return {
    x: area.x + TRIAD_IN_AREA.x,
    y: area.y + TRIAD_IN_AREA.y,
    w: TRIAD_SIZE_PX,
    h: TRIAD_SIZE_PX,
  };
}

/** The free area of a fit: the larger of the strip at the left of the cube and the triad and the
 *  strip under them, inside `free`; with them hidden, all of `free`. */
export function fitAreaOf(free: Rect, shown: boolean): Rect {
  return shown ? freeIn(free, [cubeAreaRect(free)]) : free;
}

/** The rectangles that a label of a mark must not lie on (mass_labels.ts, `labelPlace`): the
 *  cards and the bars (`cards`), and the area of the cube and the triad in `free` when they are
 *  shown. The area is not a cover of the cards or of the free area: only the labels keep off
 *  it. */
export function labelCovers(
  cards: readonly Rect[],
  free: Rect,
  shown: boolean,
): Rect[] {
  return shown ? [...cards, cubeAreaRect(free)] : [...cards];
}

/** The cards and the bars of the page: the free area is between them (panels/covers.ts). */
const COVERS = "[data-card], [data-covers]";

/** True when a change of the page can move or resize a card or a bar, so the free area can
 *  change: a change in a card or a bar (a text too), or of an element that holds one, or a card
 *  or a bar that comes or goes. A change in `own` (the area of the cube: the triad is drawn
 *  again at each view) does not count; nor does a change of an element that holds no card and
 *  no bar (a mark label). */
export function coversMayChange(
  record: Pick<MutationRecord, "type" | "target"> & {
    addedNodes: ArrayLike<Node>;
    removedNodes: ArrayLike<Node>;
  },
  own: Node,
): boolean {
  const target = record.target;
  if (own.contains(target)) return false;
  const element = target instanceof Element ? target : target.parentElement;
  if (element === null) return false;
  if (element.closest(COVERS) !== null) return true;
  if (record.type === "attributes")
    return element.querySelector(COVERS) !== null;
  const holds = (node: Node) =>
    node instanceof Element &&
    (node.matches(COVERS) || node.querySelector(COVERS) !== null);
  return (
    Array.from(record.addedNodes).some(holds) ||
    Array.from(record.removedNodes).some(holds)
  );
}

/** The place in the window of the centre of the face `end` of a cube at `rect` in `view`; null
 *  when the face is not in sight. */
export function faceOnScreen(
  end: AxisEnd,
  view: ViewState,
  rect: Rect,
): { x: number; y: number } | null {
  const { right, up, forward } = basis(view);
  const n = NORMALS[end];
  const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const toward = -dot(n, forward);
  if (toward < IN_SIGHT) return null;
  const pixels = rect.h / 2 / Math.tan(CUBE_FIELD_RAD / 2); // at a depth of one half-width
  const depth = CUBE_CAMERA - toward;
  return {
    x: rect.x + rect.w / 2 + (pixels * dot(n, right)) / depth,
    y: rect.y + rect.h / 2 - (pixels * dot(n, up)) / depth,
  };
}

/** The axis end of a direction of a face of the cube (world axes): its largest component. */
export function axisEndOf(direction: {
  x: number;
  y: number;
  z: number;
}): AxisEnd {
  const { x, y, z } = direction;
  const ax = Math.abs(x);
  const ay = Math.abs(y);
  const az = Math.abs(z);
  if (ax >= ay && ax >= az) return x > 0 ? "x" : "nx";
  if (ay >= az) return y > 0 ? "y" : "ny";
  return z > 0 ? "z" : "nz";
}

export class ViewCube {
  private readonly gizmo: ViewportGizmo;
  /** The area at the top right of the free area that holds the cube and the triad. */
  private readonly area: HTMLDivElement;
  /** The triad of the body axes in the area, under the cube. */
  private readonly triadDrawing: BodyTriad;
  /** True while a pose of the cube goes to the stage. */
  private applying = false;
  /** The `targetAt` of a turn of a click or a key (the centre of the free area, as the buttons
   *  of the view do); null for a drag. */
  private targetAt: readonly [number, number] | null = null;
  /** False after F9: the cube is hidden and not drawn. */
  private shown = true;
  private placeWanted = 0;
  /** The count of the calls of `place` (a test hook: `placed`). */
  private places = 0;
  private readonly observer: MutationObserver;
  private readonly unhooks: (() => void)[];

  /** `free`: the free area of the window now (the cube is not in it as a cover); `onperson`:
   *  called after each turn of the view by the cube. */
  constructor(
    private readonly stage: Stage,
    private readonly free: () => Rect,
    look: CubeLook,
    onperson: () => void,
  ) {
    this.area = document.createElement("div");
    this.area.dataset.cubeArea = "";
    this.area.title = BODY_AXES.title;
    Object.assign(this.area.style, {
      position: "fixed",
      pointerEvents: "none",
    });
    this.triadDrawing = new BodyTriad(look.axes);
    Object.assign(this.triadDrawing.element.style, {
      left: `${TRIAD_IN_AREA.x}px`,
      top: `${TRIAD_IN_AREA.y}px`,
    });
    this.triadDrawing.update(stage.view);
    this.area.append(this.triadDrawing.element);
    document.body.append(this.area);
    const face = (end: AxisEnd) => ({
      label: FACE_WORDS[end],
      color: look.face,
      labelColor: look.text,
      hover: { color: look.hoverFace, labelColor: look.hoverText },
    });
    const line = {
      color: look.edge,
      hover: { color: look.hoverEdge },
    };
    const options: GizmoOptions = {
      container: this.area,
      type: "rounded-cube", // the plain cube has gaps that the craft shows through
      size: CUBE_SIZE_PX,
      placement: "top-right", // the area is at the place of the cube: no offset
      offset: { top: 0, right: 0, bottom: 0, left: 0 },
      controlled: true,
      roll: false,
      up: { x: 0, y: 0, z: 1 },
      frontDirection: { x: -1, y: 0, z: 0 },
      font: { family: look.font, weight: WORD_WEIGHT, size: WORD_PX },
      radius: CUBE_RADIUS,
      onMaterial: (material) => {
        if (material.map) material.map.anisotropy = WORD_ANISOTROPY;
        return material;
      },
      edges: line,
      corners: line,
      x: face("x"),
      nx: face("nx"),
      y: face("y"),
      ny: face("ny"),
      z: face("z"),
      nz: face("nz"),
    };
    this.gizmo = new ViewportGizmo(stage.camera, stage.renderer, options);
    this.gizmo.domElement.style.pointerEvents = "auto";
    this.gizmo.domElement.dataset.viewCube = "";
    this.gizmo.target.set(...stage.view.target);
    this.gizmo.update();
    this.gizmo.addEventListener("invalidate", () => stage.invalidate());
    this.gizmo.addEventListener("start", ({ cause }) => {
      this.targetAt =
        cause === "drag" ? null : targetAtCentre(this.fitArea(), stage.size);
    });
    this.gizmo.addEventListener("change", ({ pose }) => {
      const next = viewOfPose(pose, stage.view);
      this.applying = true;
      try {
        stage.setView(
          this.targetAt === null ? next : { ...next, targetAt: this.targetAt },
        );
      } finally {
        this.applying = false;
      }
      onperson();
    });
    this.unhooks = [
      stage.watchView((view) => {
        // a view of the code or of the orbit during a turn of the cube ends the turn
        if (!this.applying && (this.gizmo.animating || this.gizmo.dragging))
          this.gizmo.cancel();
        this.gizmo.camera = stage.camera;
        this.gizmo.target.set(...view.target);
        this.gizmo.update();
        this.triadDrawing.update(view);
      }),
      stage.afterDraw(() => this.draw()),
    ];
    this.observer = new MutationObserver((records) => {
      if (records.some((r) => coversMayChange(r, this.area)))
        this.schedulePlace();
    });
    this.observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["class", "style", "hidden", "open", "data-state"],
    });
    window.addEventListener("resize", this.schedulePlace);
    this.place();
  }

  /** The axes of the tab (tab_scene.ts): the hover text of the area and the name of the triad.
   *  The directions do not change (the axes of a piece are parallel to the body axes): no
   *  frame. */
  setAxes(axes: Axes): void {
    if (this.area.title === axes.title) return;
    this.area.title = axes.title;
    this.triadDrawing.setName(axes.name);
  }

  /** Show or hide the cube and the triad (F9). A hidden cube stops its turn (the package ends
   *  a turn when it is disabled), takes no input, is not drawn and is no cover of the fit. One
   *  frame shows the change. */
  show(on: boolean): void {
    if (on === this.shown) return;
    this.shown = on;
    this.area.hidden = !on;
    this.gizmo.enabled = on;
    this.stage.invalidate();
  }

  /** Draw the cube over the frame in the target of the renderer now (the canvas, or the
   *  render target of `Stage.capture`). A hidden cube is not drawn. */
  draw(): void {
    if (this.shown) this.gizmo.render();
  }

  /** The free area of a fit, a view button and a click on the cube (`fitAreaOf`). */
  fitArea(): Rect {
    return fitAreaOf(this.free(), this.shown);
  }

  /** The rectangles that a label of a mark must not lie on now: `cards` (the cards and the
   *  bars), and the area of the cube and the triad when they are shown (`labelCovers`). */
  labelCovers(cards: readonly Rect[]): Rect[] {
    return labelCovers(cards, this.free(), this.shown);
  }

  /** The place of the cube and the triad in the window now, CSS pixels: the cover of a fit. */
  rect(): Rect {
    return cubeAreaRect(this.free());
  }

  /** The place of the cube only in the window now, CSS pixels. */
  cubeRect(): Rect {
    return cubeRect(this.free());
  }

  /** The lines of the triad now (window places, CSS pixels) and its box. */
  triad(): TriadPlace {
    const rect = triadRect(this.free());
    const { lines } = triadLayout(this.stage.view);
    const at = (p: { x: number; y: number }) => ({
      x: rect.x + p.x,
      y: rect.y + p.y,
    });
    const line = (l: TriadLine) => ({ start: at(l.start), end: at(l.end) });
    return { x: line(lines.x), y: line(lines.y), z: line(lines.z), rect };
  }

  /** The place in the window of the centre of the face `end`, or null when it is not in sight. */
  faceAt(end: AxisEnd): { x: number; y: number } | null {
    return faceOnScreen(end, this.stage.view, this.cubeRect());
  }

  /** The face whose view is the view now, or null (a turn, a drag, an edge, a corner, or a view
   *  that the cube did not give). */
  atTarget(): AxisEnd | null {
    const target = this.gizmo.atTarget?.target;
    if (!target || target.kind !== "face") return null;
    return axisEndOf(target.direction);
  }

  /** The count of the times that the cube was placed (a test reads it). */
  placed(): number {
    return this.places;
  }

  dispose(): void {
    for (const unhook of this.unhooks) unhook();
    this.observer.disconnect();
    window.removeEventListener("resize", this.schedulePlace);
    cancelAnimationFrame(this.placeWanted);
    this.gizmo.dispose();
    this.area.remove();
  }

  private readonly schedulePlace = (): void => {
    if (this.placeWanted !== 0) return;
    this.placeWanted = requestAnimationFrame(() => {
      this.placeWanted = 0;
      this.place();
    });
  };

  /** Put the area of the cube and the triad at the top right of the free area; a new place
   *  draws a frame. */
  private place(): void {
    this.places += 1;
    const area = this.rect();
    const s = this.area.style;
    const next = {
      left: `${area.x}px`,
      top: `${area.y}px`,
      width: `${area.w}px`,
      height: `${area.h}px`,
    };
    if (
      s.left === next.left &&
      s.top === next.top &&
      s.width === next.width &&
      s.height === next.height
    )
      return;
    Object.assign(s, next);
    this.stage.invalidate();
  }
}
