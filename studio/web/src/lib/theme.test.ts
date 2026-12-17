// The tokens of theme.css: each token that the page reads is defined one time, each colour has
// the contrast that the design asks for (WCAG 2), and no text is smaller than 13 px. The file
// is read as text: the test needs no browser.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";
import { AXIS_COLOURS } from "#lib/view/axes.ts";
import { GRID_COLOURS } from "#lib/view/grid.ts";
import { RING_SIGNS } from "#lib/view/gyration.ts";
import { MARK_COLOURS } from "#lib/view/mass_marks.ts";
import { WATER_COLOURS } from "#lib/view/water.ts";

const FOLDER = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(join(FOLDER, "theme.css"), "utf-8");

/** The values of the custom property `name` in the file, one for each definition. */
function definitions(name: string): string[] {
  const pattern = new RegExp(`(?<![\\w-])${name}\\s*:\\s*([^;]+);`, "g");
  return [...css.matchAll(pattern)].map((m) => m[1].trim());
}

/** The value of a token that is defined one time. */
function token(name: string): string {
  const found = definitions(name);
  expect(found, `${name} is defined one time`).toHaveLength(1);
  return found[0];
}

/** The relative luminance of a colour `#rrggbb` (WCAG 2). */
function luminance(hex: string): number {
  expect(hex, "a colour token is #rrggbb").toMatch(/^#[0-9a-f]{6}$/i);
  const [r, g, b] = [1, 3, 5].map((k) => {
    const c = parseInt(hex.slice(k, k + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The contrast ratio of two colours (WCAG 2): 1 to 21. */
function contrast(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}

const PARTS = Array.from({ length: 8 }, (_, k) => `--part-${k + 1}`);
const MARKS = [
  "--mark-checked",
  "--mark-fault",
  "--mark-busy",
  "--mark-unchecked",
];
/** The sizes that the later tasks read, with their values. */
const SIZES: Record<string, string> = {
  "--header-height": "40px",
  "--ribbon-height": "56px",
  "--foot-height": "24px",
  "--tree-width": "260px",
  "--panel-width": "340px",
  "--row-height": "28px",
  "--gap": "8px",
  "--font-size": "13px",
  "--font-size-small": "13px",
};
/** The colours of the marks of the mass, of the radars and of the propellers (the light colour
 *  of the quarters and of the casing is not a mark on the ground: it is not in this list). */
const MASS_MARKS = [
  "--mass-colour",
  "--point-mass-colour",
  "--gyration-1",
  "--gyration-2",
  "--gyration-3",
  "--device-colour",
];
/** The colours of the body axes (the triad beside the view cube and the axis lines of the
 *  view): marks on the view ground. The grid lines are not here: they are transparent and are
 *  not a signal on their own, so they have no contrast rule (theme.css). */
const VIEW_LINES = ["--axis-x", "--axis-y", "--axis-z"];
/** The tokens of the grid. */
const GRID = ["--grid-line", "--grid-minor-alpha", "--grid-major-alpha"];
/** The tokens of the water plane of a live pose. */
const WATER = ["--water-colour", "--water-alpha"];
const TOKENS = [
  ...Object.keys(SIZES),
  "--card-radius",
  "--card-shadow",
  "--edge-shadow",
  ...MARKS,
  "--view-background",
  "--panel-background",
  "--panel-text",
  "--panel-muted",
  "--panel-border",
  "--chosen-background",
  "--accent",
  "--fault-text",
  "--font",
  ...PARTS,
  "--reference-colour",
  "--frame-colour",
  "--hinge-colour",
  "--selection-colour",
  "--selection-casing",
  ...MASS_MARKS,
  "--mass-light",
  ...VIEW_LINES,
  ...GRID,
  ...WATER,
];

test("the contrast function gives the limits of WCAG 2", () => {
  expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 5);
  expect(contrast("#ffffff", "#ffffff")).toBe(1);
  expect(contrast("#767676", "#ffffff")).toBeCloseTo(4.54, 2); // the known AA grey
});

test.each(TOKENS)("%s is defined one time", (name) => {
  expect(definitions(name)).toHaveLength(1);
});

test.each(Object.entries(SIZES))("%s is %s", (name, value) => {
  expect(token(name)).toBe(value);
});

test.each(["--panel-text", "--panel-muted", "--accent", "--fault-text"])(
  "the text colour %s has 4.5:1 or more on the card",
  (name) => {
    const ratio = contrast(token(name), token("--panel-background"));
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  },
);

test.each([
  ...PARTS,
  "--frame-colour",
  "--hinge-colour",
  "--reference-colour",
  "--selection-colour",
  ...MASS_MARKS,
  ...VIEW_LINES,
])("%s has 3:1 or more on the view ground", (name) => {
  const ratio = contrast(token(name), token("--view-background"));
  expect(ratio).toBeGreaterThanOrEqual(3);
});

test.each(VIEW_LINES)(
  "%s has 4.5:1 or more on the view ground: the letter of its axis in the triad is text on the view",
  (name) => {
    const ratio = contrast(token(name), token("--view-background"));
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  },
);

test("the view cube: the word of a face has 4.5:1 or more on the face, also on the face under the pointer; the edge under the pointer has 3:1 or more on an edge and on a face", () => {
  // the roles of the cube (view/drawing.ts): the face is a card, its word the text of a card;
  // under the pointer the face is the chosen ground and its word the accent; an edge and a
  // corner are the border of a card, and the accent under the pointer
  const face = token("--panel-background");
  const edge = token("--panel-border");
  expect(contrast(token("--panel-text"), face)).toBeGreaterThanOrEqual(4.5);
  expect(
    contrast(token("--accent"), token("--chosen-background")),
  ).toBeGreaterThanOrEqual(4.5);
  expect(contrast(token("--accent"), edge)).toBeGreaterThanOrEqual(3);
  expect(contrast(token("--accent"), face)).toBeGreaterThanOrEqual(3);
  // an edge is a quiet tone: between the face and the view ground it parts them, with less
  // than the 3:1 of a mark
  expect(contrast(edge, face)).toBeGreaterThan(1.3);
  expect(contrast(edge, face)).toBeLessThan(3);
  expect(luminance(edge)).toBeLessThan(luminance(token("--view-background")));
});

test("the colours of the mass marks with no page are the tokens; ring k has the token of its sign", () => {
  expect(MARK_COLOURS).toEqual({
    mass: token("--mass-colour"),
    light: token("--mass-light"),
    pointMass: token("--point-mass-colour"),
    rings: RING_SIGNS.map((sign) => token(sign.token)),
    device: token("--device-colour"),
    selection: token("--selection-colour"),
  });
  expect(RING_SIGNS.map((sign) => sign.token)).toEqual([
    "--gyration-1",
    "--gyration-2",
    "--gyration-3",
  ]);
});

test("the colours of the axes and of the grid with no page are the tokens; each alpha of the grid is between 0 and 0.25 (the grid is discreet), the thin line under the heavy line", () => {
  expect(AXIS_COLOURS).toEqual({
    x: token("--axis-x"),
    y: token("--axis-y"),
    z: token("--axis-z"),
  });
  expect(token("--grid-line")).toMatch(/^#[0-9a-f]{6}$/i);
  const minor = parseFloat(token("--grid-minor-alpha"));
  const major = parseFloat(token("--grid-major-alpha"));
  expect(GRID_COLOURS).toEqual({
    line: token("--grid-line"),
    minorAlpha: minor,
    majorAlpha: major,
    axes: AXIS_COLOURS,
  });
  for (const alpha of [minor, major]) {
    expect(alpha).toBeGreaterThan(0);
    expect(alpha).toBeLessThan(0.25);
  }
  expect(minor).toBeLessThan(major);
});

test("the signs of the three rings of gyration have 3:1 or more on the card, and the three colours differ", () => {
  const rings = ["--gyration-1", "--gyration-2", "--gyration-3"].map(token);
  for (const colour of rings)
    expect(
      contrast(colour, token("--panel-background")),
    ).toBeGreaterThanOrEqual(3);
  expect(new Set(rings).size).toBe(3);
});

test.each(MARKS)("%s has 3:1 or more on the card", (name) => {
  const ratio = contrast(token(name), token("--panel-background"));
  expect(ratio).toBeGreaterThanOrEqual(3);
});

test.each(["--font-size", "--font-size-small"])(
  "%s is 13 px or more",
  (name) => {
    const value = token(name);
    expect(value).toMatch(/^\d+(\.\d+)?px$/);
    expect(parseFloat(value)).toBeGreaterThanOrEqual(13);
  },
);

test("the water plane with no page has the colours of the tokens: the blue of the z axis, an alpha between 0 and 0.25 (quiet)", () => {
  expect(token("--water-colour")).toBe("var(--axis-z)");
  const alpha = parseFloat(token("--water-alpha"));
  expect(WATER_COLOURS).toEqual({ colour: token("--axis-z"), alpha });
  expect(alpha).toBeGreaterThan(0);
  expect(alpha).toBeLessThan(0.25);
});
