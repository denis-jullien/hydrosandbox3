// The body axes beside the view cube: a small triad of TRIAD_SIZE_PX, under the cube, in the
// area of the cube (cube.ts holds it, places it and hides it with the cube). It has an arrow for
// each BODY axis (x forward, y starboard, z down). Each arrow points where its axis points on
// the screen now and has the letter of its axis at its tip. The triad has no card, no ground and
// no words: the hover text of the area of the cube gives the words. It is drawn over the 3-D
// view, so each arrow and each letter has a thin casing in the colour of the view ground: it
// reads over a part or a grid line too. It is an SVG that the cube draws again after each change
// of the view: it is the same on the two back ends, and it needs no frame of the renderer.
//
// The direction of an axis on the screen is the rotation of the camera only, so it is exact at
// the target. An axis that points to the person or away from the person is short on the screen:
// then a sign shows it (a dot in a circle: to the person; a cross in a circle: away).
import { basis, type Vec3, type ViewState } from "./camera.ts";

export type AxisArrow = {
  axis: "x" | "y" | "z";
  label: string;
  /** The axis on the screen: to the right, and down (screen y is down). Unit length at most. */
  dx: number;
  dy: number;
  /** The part of the axis into the screen: positive is away from the person. */
  depth: number;
};

/** The body axes in view axes (the root of the stage turns y and z). */
const AXES: { axis: AxisArrow["axis"]; label: string; view: Vec3 }[] = [
  { axis: "x", label: "x forward", view: [1, 0, 0] },
  { axis: "y", label: "y starboard", view: [0, -1, 0] },
  { axis: "z", label: "z down", view: [0, 0, -1] },
];

/** The arrows of the triad for `view`, in the order x, y, z. */
export function axisArrows(view: ViewState): AxisArrow[] {
  const { right, up, forward } = basis(view);
  const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  return AXES.map(({ axis, label, view: e }) => ({
    axis,
    label,
    dx: dot(e, right),
    dy: -dot(e, up),
    depth: dot(e, forward),
  }));
}

const SVG = "http://www.w3.org/2000/svg";
/** The width and the height of the triad, CSS pixels. */
export const TRIAD_SIZE_PX = 80;
const LENGTH = 26; // the length of an arrow in the screen plane, CSS pixels
const HEAD = 8; // the length of the head of an arrow
const HEAD_HALF = 3.5; // the half width of the head
const LINE = 2; // the width of the line of an arrow and of a sign
const CASING = 1.25; // the width of the casing on each side of a line, a head and a sign
/** The sign of an axis across the screen: a circle of the radius SIGN_RADIUS with its centre at
 *  SIGN_AT from the common start; its letter is at SIGN_LETTER from the start. */
const SIGN_RADIUS = 6;
const SIGN_LINE = 1.5; // the width of the circle and of the cross of a sign
const SIGN_DOT = 2; // the radius of the dot of a sign
const SIGN_AT = 14;
const SIGN_LETTER = 23;
/** The gap between the tip of an arrow and its letter. */
const LETTER_GAP = 4;
/** Below this length (a fraction of LENGTH) an axis has the sign of an axis across the screen. */
const SHORT = 0.4;
/** The gap between a letter and the edge of the triad: the casing of a letter stays inside. */
const EDGE = 2;
/** The colours of the body axes with no page (the tests): the tokens `--axis-x`, `--axis-y`
 *  and `--axis-z` of theme.css (theme.test.ts checks it). The page gives the tokens. Each has
 *  a contrast of 4.5:1 or more on the view ground. The letter on each arrow is the signal; the
 *  colour only helps. The axis lines of the view (grid.ts) have the same colours. */
export type AxisColours = Record<AxisArrow["axis"], string>;
export const AXIS_COLOURS: AxisColours = {
  x: "#b3261e",
  y: "#1a7e37",
  z: "#0a5cc2",
};
/** The size of the text of a letter and the box of a letter, CSS pixels. */
const LETTER_PX = 14;
const LETTER_WIDTH = 10;
const LETTER_HEIGHT = 15;

type Box = { x: number; y: number; w: number; h: number };
export type Point = { x: number; y: number };
/** An axis on the screen, CSS pixels in the box of the triad: from the common start to the
 *  place of its tip (for an axis across the screen the line is short; the sign shows it). */
export type TriadLine = { start: Point; end: Point };

/** The triad for a view, CSS pixels in its box: the arrows, the line of each axis, the centre
 *  of the sign of each axis across the screen, and the box of each letter. */
export type TriadLayout = {
  arrows: AxisArrow[];
  lines: Record<AxisArrow["axis"], TriadLine>;
  signs: Partial<Record<AxisArrow["axis"], Point>>;
  letters: Record<AxisArrow["axis"], Box>;
};

/** The layout of the triad for `view`. The box of the arrows, of the signs and of the letters
 *  is at the centre of the triad (in a view from above all arrows point down: a fixed origin
 *  leaves half of the triad empty). */
export function triadLayout(view: ViewState): TriadLayout {
  const arrows = axisArrows(view);
  // first about the origin (0, 0)
  const signs: TriadLayout["signs"] = {};
  const placed: Box[] = [];
  const extent: Point[] = [{ x: 0, y: 0 }];
  for (const arrow of arrows) {
    const length = Math.hypot(arrow.dx, arrow.dy);
    let ux: number;
    let uy: number;
    if (length >= SHORT) {
      ux = arrow.dx / length;
      uy = arrow.dy / length;
      extent.push({ x: LENGTH * arrow.dx, y: LENGTH * arrow.dy });
    } else {
      // across the screen: the sign goes to the side that the other two arrows leave free
      const others = arrows.filter((a) => a !== arrow);
      const sx = -others.reduce((s, a) => s + a.dx, 0);
      const sy = -others.reduce((s, a) => s + a.dy, 0);
      const n = Math.hypot(sx, sy);
      ux = n > 1e-6 ? sx / n : Math.SQRT1_2;
      uy = n > 1e-6 ? sy / n : Math.SQRT1_2;
      const sign = { x: SIGN_AT * ux, y: SIGN_AT * uy };
      signs[arrow.axis] = sign;
      extent.push(
        { x: sign.x - SIGN_RADIUS, y: sign.y - SIGN_RADIUS },
        { x: sign.x + SIGN_RADIUS, y: sign.y + SIGN_RADIUS },
      );
    }
    const reach = length >= SHORT ? LENGTH * length + LETTER_GAP : SIGN_LETTER;
    const box = placeLetter(reach * ux, reach * uy, ux, uy, placed);
    placed.push(box);
    extent.push({ x: box.x, y: box.y }, { x: box.x + box.w, y: box.y + box.h });
  }
  const xs = extent.map((p) => p.x);
  const ys = extent.map((p) => p.y);
  const cx = TRIAD_SIZE_PX / 2 - (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = TRIAD_SIZE_PX / 2 - (Math.min(...ys) + Math.max(...ys)) / 2;
  const start = { x: cx, y: cy };
  const lines = {} as TriadLayout["lines"];
  const letters = {} as TriadLayout["letters"];
  arrows.forEach((arrow, k) => {
    lines[arrow.axis] = {
      start,
      end: { x: cx + LENGTH * arrow.dx, y: cy + LENGTH * arrow.dy },
    };
    const sign = signs[arrow.axis];
    if (sign) signs[arrow.axis] = { x: cx + sign.x, y: cy + sign.y };
    // the box of the letter, kept inside the triad
    const box = placed[k];
    letters[arrow.axis] = {
      x: Math.min(
        Math.max(cx + box.x, EDGE),
        TRIAD_SIZE_PX - EDGE - LETTER_WIDTH,
      ),
      y: Math.min(
        Math.max(cy + box.y, EDGE),
        TRIAD_SIZE_PX - EDGE - LETTER_HEIGHT,
      ),
      w: LETTER_WIDTH,
      h: LETTER_HEIGHT,
    };
  });
  return { arrows, lines, signs, letters };
}

export class BodyTriad {
  /** The triad; the cube adds it to its area. */
  readonly element: HTMLDivElement;
  private readonly svg: SVGSVGElement;
  /** The start of the accessible name: the name of the axes of the tab (tab_scene.ts). */
  private name = "Body axes";
  private last: ViewState | null = null;

  constructor(private readonly colours: AxisColours = AXIS_COLOURS) {
    this.element = document.createElement("div");
    this.element.dataset.bodyAxes = "";
    Object.assign(this.element.style, {
      position: "absolute",
      width: `${TRIAD_SIZE_PX}px`,
      height: `${TRIAD_SIZE_PX}px`,
      // it takes the pointer: a click or a drag here does not go to the view under it
      pointerEvents: "auto",
      userSelect: "none",
      lineHeight: "0",
    });
    this.svg = document.createElementNS(SVG, "svg");
    this.svg.setAttribute("width", String(TRIAD_SIZE_PX));
    this.svg.setAttribute("height", String(TRIAD_SIZE_PX));
    this.svg.setAttribute("role", "img");
    // the casing of the arrows and of the letters (`currentColor`): the view ground
    this.svg.style.color = "var(--view-background)";
    this.element.append(this.svg);
  }

  /** The name of the axes that the triad shows (`Body axes`, `Axes of the piece`): the start
   *  of its accessible name. The directions are the same: the axes of a piece are parallel to
   *  the body axes. */
  setName(name: string): void {
    if (name === this.name) return;
    this.name = name;
    if (this.last !== null) this.update(this.last);
  }

  /** Draw the arrows for `view`. */
  update(view: ViewState): void {
    this.last = view;
    const { arrows, lines, signs, letters } = triadLayout(view);
    // all the casings first: a casing drawn after a line cuts it at the common start
    const casings: string[] = [];
    const parts: string[] = [];
    const words: string[] = [];
    for (const arrow of arrows) {
      const colour = this.colours[arrow.axis];
      const { start, end } = lines[arrow.axis];
      const sign = signs[arrow.axis];
      if (sign === undefined) {
        const length = Math.hypot(end.x - start.x, end.y - start.y);
        const ux = (end.x - start.x) / length;
        const uy = (end.y - start.y) / length;
        const bx = end.x - HEAD * ux; // the base of the head
        const by = end.y - HEAD * uy;
        const hx = HEAD_HALF * uy; // across the arrow
        const hy = HEAD_HALF * ux;
        const head = `${end.x},${end.y} ${bx - hx},${by + hy} ${bx + hx},${by - hy}`;
        casings.push(
          `<line data-casing x1="${start.x}" y1="${start.y}" x2="${bx}" y2="${by}" stroke="currentColor" stroke-width="${LINE + 2 * CASING}" stroke-linecap="round"/>`,
          `<polygon data-casing points="${head}" fill="currentColor" stroke="currentColor" stroke-width="${2 * CASING}" stroke-linejoin="round"/>`,
        );
        parts.push(
          `<line data-axis="${arrow.axis}" x1="${start.x}" y1="${start.y}" x2="${bx}" y2="${by}" stroke="${colour}" stroke-width="${LINE}" stroke-linecap="round"/>`,
          `<polygon data-axis="${arrow.axis}" points="${head}" fill="${colour}"/>`,
        );
      } else {
        const { x, y } = sign;
        const r = SIGN_RADIUS - SIGN_LINE / 2; // the outer edge of the circle: SIGN_RADIUS
        const c = (r - SIGN_LINE / 2) * Math.SQRT1_2; // the cross ends inside the circle
        // the casing is a full disc: the view does not show through the sign
        casings.push(
          `<circle data-casing cx="${x}" cy="${y}" r="${r}" fill="currentColor" stroke="currentColor" stroke-width="${SIGN_LINE + 2 * CASING}"/>`,
        );
        parts.push(
          `<circle data-sign="${arrow.axis}" cx="${x}" cy="${y}" r="${r}" fill="none" stroke="${colour}" stroke-width="${SIGN_LINE}"/>`,
          arrow.depth < 0
            ? `<circle data-sign="${arrow.axis}" cx="${x}" cy="${y}" r="${SIGN_DOT}" fill="${colour}"/>`
            : `<path data-sign="${arrow.axis}" data-away d="M${x - c},${y - c}L${x + c},${y + c}M${x - c},${y + c}L${x + c},${y - c}" stroke="${colour}" stroke-width="${SIGN_LINE}"/>`,
        );
      }
      const box = letters[arrow.axis];
      parts.push(
        `<text x="${box.x + LETTER_WIDTH / 2}" y="${box.y + LETTER_HEIGHT / 2}" text-anchor="middle" dominant-baseline="central" font-size="${LETTER_PX}" font-weight="600" fill="${colour}" stroke="currentColor" stroke-width="3" stroke-linejoin="round" paint-order="stroke">${arrow.axis}</text>`,
      );
      const length = Math.hypot(arrow.dx, arrow.dy);
      const where =
        length >= SHORT
          ? screenWords(arrow.dx / length, arrow.dy / length)
          : arrow.depth < 0
            ? "to you"
            : "away from you";
      words.push(`${arrow.label} points ${where}`);
    }
    this.svg.innerHTML = [...casings, ...parts].join("");
    this.svg.setAttribute("aria-label", `${this.name}: ${words.join("; ")}`);
  }
}

/** The words of a direction on the screen (dx right, dy down), for the accessible name. */
function screenWords(dx: number, dy: number): string {
  const words: string[] = [];
  if (dy < -0.38) words.push("up");
  if (dy > 0.38) words.push("down");
  if (dx > 0.38) words.push("right");
  if (dx < -0.38) words.push("left");
  return words.join(" and ");
}

/**
 * The box of the letter of an arrow: beside the point (px, py), on the side of the direction
 * (ux, uy). When it covers the box of an earlier letter, it moves across the arrow, away from
 * that letter (at most four steps).
 */
function placeLetter(
  px: number,
  py: number,
  ux: number,
  uy: number,
  placed: Box[],
): Box {
  const w = LETTER_WIDTH;
  const h = LETTER_HEIGHT;
  const box = {
    x: ux > 0.35 ? px : ux < -0.35 ? px - w : px - w / 2,
    y: uy > 0.35 ? py : uy < -0.35 ? py - h : py - h / 2,
    w,
    h,
  };
  const covers = (a: Box, b: Box) =>
    a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  for (let step = 0; step < 4; step++) {
    const other = placed.find((b) => covers(box, b));
    if (!other) break;
    // across the arrow, to the side away from the centre of the other letter
    let nx = -uy;
    let ny = ux;
    const ax = box.x + w / 2 - (other.x + other.w / 2);
    const ay = box.y + h / 2 - (other.y + other.h / 2);
    if (nx * ax + ny * ay < 0) {
      nx = -nx;
      ny = -ny;
    }
    box.x += nx * h;
    box.y += ny * h;
  }
  return box;
}
