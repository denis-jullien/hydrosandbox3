// The tokens of theme.css: each token that the page reads is defined one time, each colour has
// the contrast that the design asks for (WCAG 2), and no text is smaller than 13 px. The file
// is read as text: the test needs no browser.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "vitest";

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
const TOKENS = [
  ...Object.keys(SIZES),
  "--card-radius",
  "--card-shadow",
  ...MARKS,
  "--view-background",
  "--panel-background",
  "--panel-text",
  "--panel-muted",
  "--panel-border",
  "--accent",
  "--fault-text",
  "--font",
  ...PARTS,
  "--reference-colour",
  "--frame-colour",
  "--hinge-colour",
  "--selection-colour",
  "--selection-casing",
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

test.each([...PARTS, "--frame-colour", "--hinge-colour", "--reference-colour"])(
  "%s has 3:1 or more on the view ground",
  (name) => {
    const ratio = contrast(token(name), token("--view-background"));
    expect(ratio).toBeGreaterThanOrEqual(3);
  },
);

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
