// The guard of the class names. The style sheet of Tailwind is global: each utility that it
// makes is a rule for one class (`.fixed`, `.ring`, `.text-input` from the theme colour
// `input`). A class of a component of ours with the same name takes that rule too. This test
// reads the global one-class rules of the built page in the browser, and the class names of
// the `<style>` block of each component of ours in node. The two sets must not meet. The fix
// of a failure: give our class another name.
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(WEB, "src");
/** The components of the kit are made of the utilities: they are not checked. */
const KIT = join(SRC, "lib", "kit");

/** Each `.svelte` file under `folder`, but for the kit. */
function components(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return path === KIT ? [] : components(path);
    return entry.name.endsWith(".svelte") ? [path] : [];
  });
}

/** `text` without each `:global(...)` (with the brackets inside it). */
function withoutGlobal(text: string): string {
  let out = "";
  for (let at = 0; at < text.length;) {
    if (!text.startsWith(":global(", at)) {
      out += text[at];
      at += 1;
      continue;
    }
    let depth = 0;
    for (at += ":global".length; at < text.length; at += 1) {
      if (text[at] === "(") depth += 1;
      else if (text[at] === ")" && (depth -= 1) === 0) break;
    }
    at += 1;
  }
  return out;
}

/** The class names of the selectors of the `<style>` block of a component (not those inside
 *  `:global(...)`): the text before each `{` that is not an at-rule. */
export function classesOf(source: string): Set<string> {
  const found = new Set<string>();
  const style = /<style[^>]*>([\s\S]*?)<\/style>/.exec(source)?.[1] ?? "";
  let prelude = "";
  for (const char of style.replace(/\/\*[\s\S]*?\*\//g, "")) {
    if (char === "{") {
      if (!prelude.trim().startsWith("@"))
        for (const match of withoutGlobal(prelude).matchAll(
          /\.([A-Za-z_][\w-]*)/g,
        ))
          found.add(match[1]);
      prelude = "";
    } else if (char === "}" || char === ";") prelude = "";
    else prelude += char;
  }
  return found;
}

/** The names of the global one-class rules of the page: a selector that is one class, also
 *  with a pseudo-class or a pseudo-element after it, in a layer or a media rule too, and with
 *  no scope class of Svelte. */
function globalClasses(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const names = new Set<string>();
    const one = /^\.([A-Za-z_][\w-]*)(?:::?[A-Za-z-]+(?:\([^()]*\))?)*$/;
    const walk = (rules: CSSRuleList) => {
      for (const rule of rules) {
        if (rule instanceof CSSStyleRule)
          for (const selector of rule.selectorText.split(",")) {
            const name = one.exec(selector.trim())?.[1];
            if (name !== undefined && !name.startsWith("svelte-"))
              names.add(name);
          }
        if ("cssRules" in rule) walk(rule.cssRules as CSSRuleList);
      }
    };
    for (const sheet of document.styleSheets) walk(sheet.cssRules);
    return [...names];
  });
}

test("the reader of the class names of a component", () => {
  const source = `<div class="a"></div>
<style>
  /* .comment { } */
  .card { --pad: 12px; margin: 0.5em; }
  .row.selected > :global(.icon), .twisty:hover::before { color: red; }
  .tabs :global(.sv .deep:is(.x)) .after { top: 1.5px; }
  @media (prefers-reduced-motion: reduce) { .turn { animation: none; } }
  @keyframes spin { 12.5% { opacity: .5; } to { opacity: 1; } }
</style>`;
  expect([...classesOf(source)].sort()).toEqual(
    ["after", "card", "row", "selected", "tabs", "turn", "twisty"].sort(),
  );
});

test("no class of a component of ours has the name of a global rule for one class", async ({
  page,
}) => {
  const global = new Set<string>();
  for (const path of ["/?gl=webgl2", "/gallery"]) {
    await page.goto(path);
    await page.waitForFunction(() => document.styleSheets.length > 0);
    for (const name of await globalClasses(page)) global.add(name);
  }
  // the utilities of the kit are there: the reader of the rules works
  expect(global.has("flex")).toBe(true);
  expect(global.size).toBeGreaterThan(100);

  const files = components(SRC);
  expect(files.length).toBeGreaterThan(20);
  const clashes = files.flatMap((file) =>
    [...classesOf(readFileSync(file, "utf-8"))]
      .filter((name) => global.has(name))
      .map((name) => `.${name} in ${relative(WEB, file)}`),
  );
  expect(
    clashes,
    "a class of ours with the name of a global rule takes its style: rename it",
  ).toEqual([]);
});
