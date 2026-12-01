import { expect, test } from "vitest";
import type { TreeNode } from "#lib/link/protocol.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { hitsOf } from "./find.ts";
import type { ToolSpec } from "./ribbon.ts";

/** The tree of the MiniPOC after its measures. */
const tree = recordedCraft("minipoc").craft.tree;

const tool = (id: string, label: string): ToolSpec => ({
  id,
  label,
  icon: id,
  group: "Thing",
  pressed: null,
  title: null,
});
const TOOLS = [
  tool("show_text", "Show text"),
  tool("isolate", "Isolate"),
  tool("fit", "Fit"),
];

test("the rows whose label starts with the text come first", () => {
  const hits = hitsOf(tree, [], "rud");
  expect(hits.map((h) => h.label)).toEqual([
    "rudder_stbd",
    "rudder_port",
    "y_rud_m", // it holds `rud`, it does not start with it
  ]);
  expect(hits.every((h) => h.run === "row")).toBe(true);
});

test("each word of the text must be in the label, in any order, case ignored", () => {
  expect(hitsOf(tree, [], "port rud").map((h) => h.label)).toEqual([
    "rudder_port",
  ]);
  expect(hitsOf(tree, [], "PORT Rud").map((h) => h.label)).toEqual([
    "rudder_port",
  ]);
});

test("a row gives its id and its crumb as the hint", () => {
  const [hit] = hitsOf(tree, [], "rudder_port");
  expect(hit).toEqual({
    id: "parts/aft/rudder_port",
    label: "rudder_port",
    hint: "Craft › Parts › aft",
    run: "row",
  });
});

test("a row that selects nothing is not a hit: a piece, a section", () => {
  expect(hitsOf(tree, [], "aft").map((h) => h.label)).not.toContain("aft");
  expect(hitsOf(tree, [], "front_strut").map((h) => h.label)).toEqual([
    "front_strut_stbd",
    "front_strut_port",
    "front (piece front_strut)", // a source row: it holds the text
  ]);
  expect(hitsOf(tree, [], "craft").map((h) => h.label)).toEqual([
    "craft_mass_kg",
  ]);
});

test("a flap row, a gate row and a value row are hits", () => {
  expect(hitsOf(tree, [], "port_half")[0]).toMatchObject({
    id: "parts/front_foil/flaps/port_half",
    hint: "Craft › Parts › front_foil",
  });
  expect(hitsOf(tree, [], "ring_aspect")[0].hint).toBe("Craft › Mesh");
  expect(hitsOf(tree, [], "x_ref")[0].id).toBe("values/x_ref_lcb_m");
});

test("the tools of the ribbon are hits, with the hint `tool`", () => {
  const hits = hitsOf(tree, TOOLS, "fit");
  expect(hits[0]).toEqual({
    id: "fit",
    label: "Fit",
    hint: "tool",
    run: "tool",
  });
  // the switch of the text card is a tool that is always there, with its key
  expect(hitsOf(tree, TOOLS, "text")).toEqual([
    { id: "text", label: "Text", hint: "tool, F8", run: "tool" },
    { id: "show_text", label: "Show text", hint: "tool", run: "tool" },
  ]);
});

test("the tools that are always there are hits with no selection: the views, the camera, the layers, F9", () => {
  expect(hitsOf(tree, [], "fit").map((h) => [h.id, h.label])).toEqual([
    ["fit_all", "Fit all"],
  ]);
  expect(hitsOf(tree, [], "side")).toEqual([
    { id: "view_side", label: "Side", hint: "tool", run: "tool" },
  ]);
  expect(hitsOf(tree, [], "ortho")[0].id).toBe("orthographic");
  expect(hitsOf(tree, [], "layers")[0].id).toBe("layers");
  expect(hitsOf(tree, [], "hide")[0]).toEqual({
    id: "hide_cards",
    label: "Hide the cards",
    hint: "tool, F9",
    run: "tool",
  });
});

test("the empty text gives the tools of the ribbon, the tools that are always there, then the group rows", () => {
  const hits = hitsOf(tree, TOOLS, "  ");
  expect(hits.map((h) => h.label)).toEqual([
    "Show text",
    "Isolate",
    "Fit",
    "Text",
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
    "References",
    "Source files",
    "Values",
    "Parts",
    "Joints",
    "Servos",
    "Propulsion",
    "Mass",
    "Sensors",
    "Mesh",
  ]);
  expect(hits[14]).toEqual({
    id: "references",
    label: "References",
    hint: "Sources",
    run: "row",
  });
});

test("at most 50 hits", () => {
  const row = (k: number): TreeNode => ({
    id: `values/v${k}`,
    label: `v${k}`,
    state: "good",
    count: null,
    note: null,
    thing: null,
    icon: "value",
    mark: null,
    inside: `v${k}`,
    group: "values",
    gate: null,
    children: [],
  });
  const many: TreeNode[] = [
    {
      ...row(0),
      id: "values",
      label: "Values",
      icon: "group",
      inside: null,
      children: Array.from({ length: 60 }, (_, k) => row(k)),
    },
  ];
  const hits = hitsOf(many, [], "v");
  expect(hits).toHaveLength(50);
  expect(hits[0].label).toBe("Values"); // the group row is first in the tree
});

test("each piece of the craft has a hit that opens its tab, after the tools", () => {
  const pieces = ["front_strut", "aft"];
  const hits = hitsOf(tree, [], "in a tab", pieces);
  expect(hits.map((h) => [h.label, h.id, h.run, h.hint])).toEqual([
    ["Open front_strut in a tab", "front_strut", "open", "tab"],
    ["Open aft in a tab", "aft", "open", "tab"],
  ]);
  expect(hitsOf(tree, [], "aft in", pieces).map((h) => h.label)).toEqual([
    "Open aft in a tab",
  ]);
  // an empty text: the tools, then the pieces, then the groups
  const all = hitsOf(tree, [], "", pieces).map((h) => h.run);
  expect(all.indexOf("open")).toBe(all.lastIndexOf("tool") + 1);
  expect(hitsOf(tree, [], "in a tab")).toEqual([]);
});
