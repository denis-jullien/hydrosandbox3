import { expect, test } from "vitest";
import type { TreeNode } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { hitsOf } from "./find.ts";
import type { ToolSpec } from "./ribbon.ts";

/** The tree of the MiniPOC. */
const tree = recordedOf("minipoc", "tree").nodes;

const tool = (id: string, label: string): ToolSpec => ({
  id,
  label,
  icon: id,
  group: "Thing",
  pressed: null,
  title: null,
});
const TOOLS = [tool("isolate", "Isolate"), tool("fit", "Fit")];

test("the rows whose label starts with the text come first", () => {
  const hits = hitsOf(tree, [], "rud");
  expect(hits.map((h) => h.label)).toEqual(["rudder_stbd", "rudder_port"]);
  expect(hits.every((h) => h.run === "row")).toBe(true);
  // no label starts with `port`: the hits are in the order of the tree
  expect(
    hitsOf(tree, [], "port")
      .map((h) => h.label)
      .slice(0, 3),
  ).toEqual(["flap_port", "elevator_port", "front_strut_port"]);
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
    id: "struts/rudder_port",
    label: "rudder_port",
    hint: "Craft › Struts",
    run: "row",
  });
});

test("a row that selects nothing is not a hit: a section; Mesh selects its group", () => {
  expect(hitsOf(tree, [], "craft")).toEqual([]);
  expect(hitsOf(tree, [], "mesh").map((h) => h.id)).toEqual(["mesh"]);
  expect(hitsOf(tree, [], "front_strut").map((h) => h.label)).toEqual([
    "front_strut_port",
    "front_strut_stbd",
  ]);
});

test("a flap row, a source row and a row of SOLVE are hits", () => {
  expect(hitsOf(tree, [], "flap_port")[0]).toMatchObject({
    id: "foils/front_foil/flaps/flap_port",
    hint: "Craft › Foils › front_foil",
  });
  expect(hitsOf(tree, [], "front_251017")[0]).toMatchObject({
    id: "files/assets/front_251017_v4.foil",
    hint: "Sources",
  });
  expect(hitsOf(tree, [], "settings")[0].hint).toBe("Solve");
});

test("the tools of the ribbon are hits, with the hint `tool`", () => {
  const hits = hitsOf(tree, TOOLS, "fit");
  expect(hits[0]).toEqual({
    id: "fit",
    label: "Fit",
    hint: "tool",
    run: "tool",
  });
  expect(hitsOf(tree, TOOLS, "isol")).toEqual([
    { id: "isolate", label: "Isolate", hint: "tool", run: "tool" },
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
  expect(hitsOf(tree, [], "follow")).toEqual([
    {
      id: "follow",
      label: "Follow in the editor",
      hint: "tool",
      run: "tool",
    },
  ]);
  expect(hitsOf(tree, [], "code").map((h) => h.id)).not.toContain("code");
});

test("the empty text gives the tools of the ribbon, the tools that are always there, then the group rows", () => {
  const hits = hitsOf(tree, TOOLS, "  ");
  expect(hits.map((h) => h.label)).toEqual([
    "Isolate",
    "Fit",
    "Follow in the editor",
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
    "Mass",
    "Foils",
    "Struts",
    "Pods",
    "Propulsion",
    "Sensors",
    "Joints",
    "Actuators",
    "Mesh",
    "Checks",
  ]);
  expect(hits[13]).toEqual({
    id: "mass",
    label: "Mass",
    hint: "Craft",
    run: "row",
  });
});

test("at most 50 hits", () => {
  const row = (k: number): TreeNode => ({
    id: `mass/m${k}`,
    label: `m${k}`,
    state: "good",
    count: null,
    note: null,
    thing: `m${k}`,
    icon: "point_mass",
    mark: null,
    inside: null,
    group: null,
    gate: null,
    built: false,
    shows: null,
    children: [],
  });
  const many: TreeNode[] = [
    {
      ...row(0),
      id: "mass",
      label: "Mass",
      thing: null,
      icon: "group",
      group: "mass",
      children: Array.from({ length: 60 }, (_, k) => row(k)),
    },
  ];
  const hits = hitsOf(many, [], "m");
  expect(hits).toHaveLength(50);
  expect(hits[0].label).toBe("Mass"); // the group row is first in the tree
});
