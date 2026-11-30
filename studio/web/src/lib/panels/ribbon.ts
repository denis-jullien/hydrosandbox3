// The tools of the ribbon (design 9 of the page redesign) as data: which tools the selection
// has, their state, and the word at the left of the ribbon. The rules read only what the page
// holds (the selection, the craft, the scene, the layers): a part with a loft is a part of
// `scene.parts`, a reference and a frame are things with the prefix of their key. The functions
// are pure; Ribbon.svelte draws the tools and Workbench.svelte gives each tool its action.
import { keyOf } from "#lib/keys.ts";
import type {
  CraftMessage,
  SceneMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { LayerName, Layers } from "#lib/state/layers.svelte.ts";
import type { Selection } from "#lib/state/selection.svelte.ts";
import { subjectOf } from "./shell.ts";
import { displayName, rowsOfGate } from "./thing.ts";
import { firstNode, type Selected } from "./tree.ts";

/** A tool of the ribbon. `group`: the group of tools it is in (`Thing`, `Display`). `pressed`:
 *  null for an action, the state for a switch. `title`: the hover text, with the key of the
 *  tool when it has one. */
export type ToolSpec = {
  id: string;
  label: string;
  icon: string;
  group: string;
  pressed: boolean | null;
  title: string | null;
};

/** The forms of the selection that decide the tools. */
type Held = Pick<Selection, "things" | "group" | "gate">;

/** The prefixes of the keys of `craft.things` for a reference and a frame (protocol.ts). */
const REFERENCE = "references.";
const FRAME = "frames.";

/** The layers that a part sets for itself in the ribbon: the label, the icon (the hinge lines
 *  have the drawing of a flap) and the hover words. */
const PART_LAYERS: readonly {
  layer: LayerName;
  label: string;
  icon: string;
  words: string;
}[] = [
  { layer: "loft", label: "Loft", icon: "loft", words: "Loft" },
  { layer: "lattice", label: "Lattice", icon: "lattice", words: "Lattice" },
  {
    layer: "outlines",
    label: "Outlines",
    icon: "outlines",
    words: "Section outlines",
  },
  {
    layer: "hinges",
    label: "Hinges",
    icon: "flap",
    words: "Hinge lines of the flaps",
  },
];

/** True when the view draws something of the thing `key` that a fit can show: the loft of a
 *  part of the scene, a reference (from its own message), the pivot of a frame of the scene. */
function drawn(key: string, scene: SceneMessage | null): boolean {
  if (key.startsWith(REFERENCE)) return true;
  if (key.startsWith(FRAME))
    return scene?.frames.some((f) => FRAME + f.name === key) ?? false;
  return scene?.parts.some((p) => p.name === key) ?? false;
}

/** The keys of the things of `node` and of the rows under it, depth first, each one time; a
 *  gate row gives the things that the gate checks. */
function thingsUnder(node: TreeNode, craft: CraftMessage): string[] {
  const found = new Set<string>();
  const walk = (row: TreeNode) => {
    if (row.thing !== null) found.add(row.thing);
    if (row.gate !== null)
      for (const check of rowsOfGate(craft, row.gate))
        if (check.thing !== null) found.add(check.thing);
    row.children.forEach(walk);
  };
  walk(node);
  return [...found];
}

/**
 * The things that Fit shows for the selection: the selected things, the things of the rows of
 * a selected group, or the parts that a selected gate checks; only those that the view draws
 * (a servo, a shaft, a value have nothing to fit to). Empty when nothing is selected.
 */
export function fitTargets(
  selection: Held,
  craft: CraftMessage | null,
  scene: SceneMessage | null,
): string[] {
  if (craft === null) return [];
  let held: string[] = [...selection.things];
  if (selection.gate !== null) {
    held = rowsOfGate(craft, selection.gate).flatMap((check) =>
      check.thing === null ? [] : [check.thing],
    );
  } else if (selection.group !== null) {
    const { group } = selection;
    const row = firstNode(
      craft.tree,
      (n) => n.group === group && n.inside === null,
    );
    held = row === null ? [] : thingsUnder(row, craft);
  }
  return [...new Set(held)].filter((key) => drawn(key, scene));
}

/** The one selected part with a loft, or null: its layers have switches in the ribbon. */
function partOf(things: readonly string[], scene: SceneMessage | null) {
  if (things.length !== 1) return null;
  return scene?.parts.find((p) => p.name === things[0]) ?? null;
}

/** True when the selected things are the isolated things (in any order). */
function isIsolated(things: readonly string[], layers: Layers): boolean {
  const isolated = layers.isolated;
  if (isolated === null || isolated.length !== things.length) return false;
  return things.every((thing) => isolated.includes(thing));
}

/**
 * The tools of the selection, in their order (design 9). A thing: Show text; Isolate when each
 * selected thing is a part with a loft or a reference; Fit when the view draws something of
 * the selection. One part with a loft: the switches of its own layers too (the hinge lines only
 * when it has flaps: else the switch draws nothing). A group or a gate: Fit when the view draws
 * something of its rows. Nothing selected, or no craft: no tool.
 */
export function toolsOf(
  selection: Held,
  craft: CraftMessage | null,
  scene: SceneMessage | null,
  layers: Layers,
): ToolSpec[] {
  if (craft === null) return [];
  const { things } = selection;
  const name = things.length > 0 ? displayName(things[0]) : null;
  const tools: ToolSpec[] = [];
  if (things.length > 0) {
    const key = keyOf("toggle_text");
    tools.push({
      id: "show_text",
      label: "Show text",
      icon: "text",
      group: "Thing",
      pressed: null,
      title: key === null ? "Show text" : `Show text (${key})`,
    });
    const isolable = things.every(
      (thing) =>
        thing.startsWith(REFERENCE) ||
        (scene?.parts.some((p) => p.name === thing) ?? false),
    );
    if (isolable) {
      const pressed = isIsolated(things, layers);
      tools.push({
        id: "isolate",
        label: "Isolate",
        icon: "isolate",
        group: "Thing",
        pressed,
        title: pressed
          ? "Isolate is on: click to show all parts again"
          : `Isolate: hide the parts other than ${name}`,
      });
    }
  }
  if (fitTargets(selection, craft, scene).length > 0) {
    tools.push({
      id: "fit",
      label: "Fit",
      icon: "fit",
      group: "Thing",
      pressed: null,
      title:
        name === null
          ? "Fit: show all of the selection"
          : `Fit: show all of ${name}`,
    });
  }
  const part = partOf(things, scene);
  if (part !== null) {
    for (const { layer, label, icon, words } of PART_LAYERS) {
      if (layer === "hinges" && part.flaps.length === 0) continue;
      tools.push({
        id: layer,
        label,
        icon,
        group: "Display",
        pressed: layers.visibleOf(layer, part.name),
        title: `${words} of ${part.name}`,
      });
    }
  }
  return tools;
}

/**
 * The word at the left of the ribbon, in capitals: the kind of the row of the selected thing
 * (shell.ts `subjectOf`, `kindOf`; a flap gives `FLAP`), the label of a selected group, the kind of the row
 * of a place inside a group (a value gives `VALUE`), `GATE` for a gate. Null when nothing is
 * selected or there is no craft: the header has the name of the craft.
 */
export function kindWord(
  selection: Selected,
  craft: CraftMessage | null,
): string | null {
  if (craft === null) return null;
  const subject = subjectOf(craft, selection, null);
  if (subject === null) return null;
  if (subject.thing !== null) return (subject.kind ?? "").toUpperCase();
  if (selection.gate !== null) return "GATE";
  const { group, inside } = selection;
  if (group === null) return null;
  const row = firstNode(
    craft.tree,
    (n) => n.group === group && n.inside === inside,
  );
  if (row === null) return group.toUpperCase();
  return (inside === null ? row.label : row.icon).toUpperCase();
}
