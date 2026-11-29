// The axes marker: a small panel in the lower right corner of the window, under the text
// panel, with an arrow for each BODY axis (x forward, y starboard, z down). Each arrow points
// where its axis points on the screen now. It is an SVG overlay that the page sets again after
// each change of the view: it is the same on the two back ends, and it needs no frame of the
// renderer.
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

/** The arrows of the marker for `view`, in the order x, y, z. */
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
const WIDTH = 270;
const HEIGHT = 128;
/** The gap under the marker: the line of the back end is there. CSS pixels. */
const BOTTOM = 40;
/** The height of the lower right corner that the marker and the line of the back end take,
 *  CSS pixels: the text panel ends above it. */
export const MARKER_SPACE = BOTTOM + HEIGHT;
const LENGTH = 36; // the length of an arrow in the screen plane, CSS pixels
/** Below this length (a fraction of LENGTH) an axis has the sign of an axis across the screen. */
const SHORT = 0.4;
/** The colours of the arrows: each has a contrast of 4.5:1 or more on white. The word on each
 *  arrow is the signal; the colour only helps. */
const COLOURS = { x: "#b3261e", y: "#1a7f37", z: "#0a5cc2" } as const;
/** The box of a word: about 7.5 px for each character of 13 px text, 16 px high. */
const CHAR_WIDTH = 7.5;
const LABEL_HEIGHT = 16;

type Box = { x: number; y: number; w: number; h: number };

export class AxesMarker {
  /** The panel; the page adds it to the document. */
  readonly element: HTMLDivElement;
  private readonly svg: SVGSVGElement;

  constructor() {
    this.element = document.createElement("div");
    this.element.className = "axes-marker";
    this.element.dataset.covers = ""; // the free area of the view leaves it out
    Object.assign(this.element.style, {
      position: "fixed",
      right: "var(--gap)",
      bottom: `${BOTTOM}px`, // above the line of the back end
      background: "var(--panel-background)",
      color: "var(--panel-text)",
      borderRadius: "10px",
      boxShadow: "var(--panel-shadow)",
      pointerEvents: "none",
      lineHeight: "0",
    });
    this.svg = document.createElementNS(SVG, "svg");
    this.svg.setAttribute("width", String(WIDTH));
    this.svg.setAttribute("height", String(HEIGHT));
    this.svg.setAttribute("viewBox", `0 0 ${WIDTH} ${HEIGHT}`);
    this.svg.setAttribute("role", "img");
    this.element.append(this.svg);
  }

  /** Draw the arrows for `view`. */
  update(view: ViewState): void {
    const arrows = axisArrows(view);
    const cx = WIDTH / 2;
    const cy = HEIGHT / 2;
    const parts: string[] = [];
    const words: string[] = [];
    const placed: Box[] = [];
    for (const arrow of arrows) {
      const colour = COLOURS[arrow.axis];
      const length = Math.hypot(arrow.dx, arrow.dy);
      let ux: number;
      let uy: number;
      if (length >= SHORT) {
        ux = arrow.dx / length;
        uy = arrow.dy / length;
        const tx = cx + LENGTH * arrow.dx;
        const ty = cy + LENGTH * arrow.dy;
        const bx = tx - 9 * ux; // the base of the head
        const by = ty - 9 * uy;
        parts.push(
          `<line x1="${cx}" y1="${cy}" x2="${bx}" y2="${by}" stroke="${colour}" stroke-width="2.5"/>`,
          `<polygon points="${tx},${ty} ${bx - 4.5 * uy},${by + 4.5 * ux} ${bx + 4.5 * uy},${by - 4.5 * ux}" fill="${colour}"/>`,
        );
      } else {
        // across the screen: the word goes to the side that the other two arrows leave free
        const others = arrows.filter((a) => a !== arrow);
        const sx = -others.reduce((s, a) => s + a.dx, 0);
        const sy = -others.reduce((s, a) => s + a.dy, 0);
        const n = Math.hypot(sx, sy);
        ux = n > 1e-6 ? sx / n : Math.SQRT1_2;
        uy = n > 1e-6 ? sy / n : Math.SQRT1_2;
        const ox = cx + 16 * ux;
        const oy = cy + 16 * uy;
        parts.push(
          `<circle cx="${ox}" cy="${oy}" r="6" fill="none" stroke="${colour}" stroke-width="2"/>`,
          arrow.depth < 0
            ? `<circle cx="${ox}" cy="${oy}" r="2" fill="${colour}"/>`
            : `<path d="M${ox - 4},${oy - 4}L${ox + 4},${oy + 4}M${ox - 4},${oy + 4}L${ox + 4},${oy - 4}" stroke="${colour}" stroke-width="2"/>`,
        );
      }
      const reach = length >= SHORT ? LENGTH * length + 7 : 28;
      const box = placeLabel(
        arrow.label,
        cx + reach * ux,
        cy + reach * uy,
        ux,
        uy,
        placed,
      );
      placed.push(box);
      parts.push(
        `<text x="${box.x}" y="${box.y + LABEL_HEIGHT / 2}" dominant-baseline="central" font-size="13" fill="currentColor">${arrow.label}</text>`,
      );
      const where =
        length >= SHORT
          ? screenWords(arrow.dx / length, arrow.dy / length)
          : arrow.depth < 0
            ? "to you"
            : "away from you";
      words.push(`${arrow.label} points ${where}`);
    }
    this.svg.innerHTML = parts.join("");
    this.svg.setAttribute("aria-label", `Body axes: ${words.join("; ")}`);
  }

  dispose(): void {
    this.element.remove();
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
 * The box of the word of an arrow: beside the point (px, py), on the side of the direction
 * (ux, uy). When it covers the box of an earlier word, it moves across the arrow, away from
 * that word (at most four steps). It stays inside the marker.
 */
function placeLabel(
  label: string,
  px: number,
  py: number,
  ux: number,
  uy: number,
  placed: Box[],
): Box {
  const w = label.length * CHAR_WIDTH;
  const h = LABEL_HEIGHT;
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
    // across the arrow, to the side away from the centre of the other word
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
  box.x = Math.min(Math.max(box.x, 4), WIDTH - 4 - w);
  box.y = Math.min(Math.max(box.y, 4), HEIGHT - 4 - h);
  return box;
}
