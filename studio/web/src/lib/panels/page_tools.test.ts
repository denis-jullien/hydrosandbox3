import { expect, test } from "vitest";
import { LAYER_TOOLS } from "./ribbon.ts";
import {
  PAGE_TOOLS,
  pageActionsOf,
  VIEWS,
  type PageRun,
} from "./page_tools.ts";

/** A run that writes each call. */
function recordedRun(): { run: PageRun; calls: string[] } {
  const calls: string[] = [];
  const run: PageRun = {
    code: () => calls.push("code"),
    fitAll: () => calls.push("fit all"),
    preset: (name) => calls.push(`preset ${name}`),
    camera: (ortho) => calls.push(ortho ? "orthographic" : "perspective"),
    layers: () => calls.push("layers"),
    hideCards: () => calls.push("hide"),
  };
  return { run, calls };
}

test("each tool that is always there has an action, and the action runs the function of its control", () => {
  const { run, calls } = recordedRun();
  const actions = pageActionsOf(run);
  for (const tool of PAGE_TOOLS) actions[tool.id]();
  expect(calls).toEqual([
    "code",
    "fit all",
    ...VIEWS.map((view) => `preset ${view.name}`),
    "perspective",
    "orthographic",
    "layers",
    "hide",
  ]);
  expect(Object.keys(actions).sort()).toEqual(
    PAGE_TOOLS.map((tool) => tool.id).sort(),
  );
});

test("the tools that are always there: their labels, the keys of the code card and of F9, ids apart from the ribbon", () => {
  expect(PAGE_TOOLS.map((tool) => tool.label)).toEqual([
    "Code",
    "Fit all",
    "Top",
    "Side",
    "Front",
    "Back",
    "3/4",
    "Perspective",
    "Orthographic",
    "Layers",
    "Hide the cards",
  ]);
  expect(PAGE_TOOLS.find((tool) => tool.id === "code")?.key).toBe("F8");
  expect(PAGE_TOOLS.find((tool) => tool.id === "hide_cards")?.key).toBe("F9");
  const ribbon = ["show_code", "isolate", "fit", "as_all"];
  for (const { layer } of LAYER_TOOLS) ribbon.push(layer);
  for (const tool of PAGE_TOOLS) expect(ribbon).not.toContain(tool.id);
});
