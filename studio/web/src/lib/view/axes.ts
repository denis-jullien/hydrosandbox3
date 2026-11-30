// The axes marker: a small panel in the lower right corner of the window, above the foot line,
// with an arrow for each BODY axis (x forward, y starboard, z down). Each arrow points where
// its axis points on the screen now and has the letter of its axis at its tip. The words of
// the three axes are in a list beside the arrows: the marker is small (160 x 88 px), and a
// word at the tip of an arrow does not fit in it. It is an SVG overlay that the page sets
// again after each change of the view: it is the same on the two back ends, and it needs no
// frame of the renderer.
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
/** The size of the marker, CSS pixels (design 6: at most 160 x 90). */
export const MARKER_WIDTH = 160;
export const MARKER_HEIGHT = 88;
/** The width of the left part of the marker: the arrows and their letters stay in it. */
const ARROWS_WIDTH = 78;
/** The left edge of the list of the words, and the height of one of its lines. */
const WORDS_LEFT = 84;
const WORDS_LINE = 20;
const LENGTH = 22; // the length of an arrow in the screen plane, CSS pixels
/** Below this length (a fraction of LENGTH) an axis has the sign of an axis across the screen. */
const SHORT = 0.4;
/** The colours of the body axes with no page (the tests): the tokens `--axis-x`, `--axis-y`
 *  and `--axis-z` of theme.css (theme.test.ts checks it). The page gives the tokens. Each has
 *  a contrast of 4.5:1 or more on white. The letter on each arrow is the signal; the colour
 *  only helps. The axis lines of the view (grid.ts) have the same colours. */
export type AxisColours = Record<AxisArrow["axis"], string>;
export const AXIS_COLOURS: AxisColours = {
  x: "#b3261e",
  y: "#1a7f37",
  z: "#0a5cc2",
};
/** The box of a letter of 13 px text. */
const LETTER_WIDTH = 9;
const LETTER_HEIGHT = 14;

type Box = { x: number; y: number; w: number; h: number };

export class AxesMarker {
  /** The panel; the page adds it to the document. */
  readonly element: HTMLDivElement;
  private readonly svg: SVGSVGElement;

  constructor(private readonly colours: AxisColours = AXIS_COLOURS) {
    this.element = document.createElement("div");
    this.element.className = "axes-marker";
    this.element.dataset.covers = ""; // the free area of the view leaves it out
    Object.assign(this.element.style, {
      position: "fixed",
      right: "var(--gap)",
      bottom: "calc(var(--foot-height) + var(--gap))", // above the foot line
      boxSizing: "border-box",
      background: "var(--panel-background)",
      color: "var(--panel-text)",
      border: "1px solid var(--panel-border)",
      borderRadius: "var(--card-radius)",
      boxShadow: "var(--card-shadow)",
      pointerEvents: "none",
      lineHeight: "0",
    });
    this.svg = document.createElementNS(SVG, "svg");
    // the border of the panel is inside the size of the marker
    this.svg.setAttribute("width", String(MARKER_WIDTH - 2));
    this.svg.setAttribute("height", String(MARKER_HEIGHT - 2));
    this.svg.setAttribute(
      "viewBox",
      `1 1 ${MARKER_WIDTH - 2} ${MARKER_HEIGHT - 2}`,
    );
    this.svg.setAttribute("role", "img");
    this.element.append(this.svg);
  }

  /** Draw the arrows for `view`. */
  update(view: ViewState): void {
    const arrows = axisArrows(view);
    // The origin of the arrows: the box of the origin and of the three tips is at the centre
    // of the part for the arrows (in a view from above all arrows point down: a fixed origin
    // leaves half of the part empty).
    const xs = [0, ...arrows.map((a) => LENGTH * a.dx)];
    const ys = [0, ...arrows.map((a) => LENGTH * a.dy)];
    const cx = ARROWS_WIDTH / 2 - (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = MARKER_HEIGHT / 2 - (Math.min(...ys) + Math.max(...ys)) / 2;
    /** The middle line of the list of the words. */
    const middle = MARKER_HEIGHT / 2;
    const parts: string[] = [];
    const words: string[] = [];
    const placed: Box[] = [];
    arrows.forEach((arrow, k) => {
      const colour = this.colours[arrow.axis];
      const length = Math.hypot(arrow.dx, arrow.dy);
      let ux: number;
      let uy: number;
      if (length >= SHORT) {
        ux = arrow.dx / length;
        uy = arrow.dy / length;
        const tx = cx + LENGTH * arrow.dx;
        const ty = cy + LENGTH * arrow.dy;
        const bx = tx - 7 * ux; // the base of the head
        const by = ty - 7 * uy;
        parts.push(
          `<line x1="${cx}" y1="${cy}" x2="${bx}" y2="${by}" stroke="${colour}" stroke-width="2"/>`,
          `<polygon points="${tx},${ty} ${bx - 3.5 * uy},${by + 3.5 * ux} ${bx + 3.5 * uy},${by - 3.5 * ux}" fill="${colour}"/>`,
        );
      } else {
        // across the screen: the sign goes to the side that the other two arrows leave free
        const others = arrows.filter((a) => a !== arrow);
        const sx = -others.reduce((s, a) => s + a.dx, 0);
        const sy = -others.reduce((s, a) => s + a.dy, 0);
        const n = Math.hypot(sx, sy);
        ux = n > 1e-6 ? sx / n : Math.SQRT1_2;
        uy = n > 1e-6 ? sy / n : Math.SQRT1_2;
        const ox = cx + 11 * ux;
        const oy = cy + 11 * uy;
        parts.push(
          `<circle cx="${ox}" cy="${oy}" r="5" fill="none" stroke="${colour}" stroke-width="1.75"/>`,
          arrow.depth < 0
            ? `<circle cx="${ox}" cy="${oy}" r="1.75" fill="${colour}"/>`
            : `<path d="M${ox - 3.2},${oy - 3.2}L${ox + 3.2},${oy + 3.2}M${ox - 3.2},${oy + 3.2}L${ox + 3.2},${oy - 3.2}" stroke="${colour}" stroke-width="1.75"/>`,
        );
      }
      const reach = length >= SHORT ? LENGTH * length + 4 : 20;
      const box = placeLetter(cx + reach * ux, cy + reach * uy, ux, uy, placed);
      placed.push(box);
      const letter = `font-size="13" font-weight="600" fill="${colour}"`;
      parts.push(
        `<text data-letter="${arrow.axis}" x="${box.x + LETTER_WIDTH / 2}" y="${box.y + LETTER_HEIGHT / 2}" text-anchor="middle" dominant-baseline="central" ${letter}>${arrow.axis}</text>`,
      );
      // the line of the list: the letter in its colour, then the word of the axis
      const word = arrow.label.slice(arrow.axis.length);
      parts.push(
        `<text data-word="${arrow.axis}" x="${WORDS_LEFT}" y="${middle + (k - 1) * WORDS_LINE}" dominant-baseline="central" font-size="13" fill="currentColor"><tspan ${letter}>${arrow.axis}</tspan>${word}</text>`,
      );
      const where =
        length >= SHORT
          ? screenWords(arrow.dx / length, arrow.dy / length)
          : arrow.depth < 0
            ? "to you"
            : "away from you";
      words.push(`${arrow.label} points ${where}`);
    });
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
 * The box of the letter of an arrow: beside the point (px, py), on the side of the direction
 * (ux, uy). When it covers the box of an earlier letter, it moves across the arrow, away from
 * that letter (at most four steps). It stays inside the part of the marker for the arrows.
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
  box.x = Math.min(Math.max(box.x, 3), ARROWS_WIDTH - 3 - w);
  box.y = Math.min(Math.max(box.y, 3), MARKER_HEIGHT - 3 - h);
  return box;
}
