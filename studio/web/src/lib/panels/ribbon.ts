// The tools of the ribbon (design 9 of the page redesign) as data: which tools the selection has,
// their state, the action of each, and the word at the left of the ribbon. The rules read only what
// the page holds (the selection, the craft, its tree, the checks, the scene, the layers, what the
// view draws): a part with a loft is a part of `scene.parts`; a part has a lattice when its
// `lattice` message came; a reference is drawn when it was read; a reference is a thing with the
// prefix of its key; a frame is a frame of the scene (view/sets.ts, `frameOfThing`); a mass mark
// (of the body, a point mass, a radar, a propeller) is drawn when the one rule of the view says so
// (view/show.ts, `shownOf`). Ribbon.svelte draws the tools; Workbench.svelte gives the functions
// of the page to `actionsOf`.
import type { TreeNode } from "#lib/link/protocol.ts";
import type {
  LatticeData,
  ReferenceData,
  Session,
} from "#lib/link/session.svelte.ts";
import type { LayerName, Layers } from "#lib/state/layers.svelte.ts";
import { frameOfThing, type CraftScene } from "#lib/view/sets.ts";
import { shownOf, type ShownLayers } from "#lib/view/show.ts";

import { kindText, type Subject } from "./shell.ts";
import { displayName, rowsOfGate } from "./thing.ts";
import { firstNode, massShown, type Selected } from "./tree.ts";

/** A tool of the ribbon. `group`: the group of tools it is in (`Thing`, `Display`). `pressed`:
 *  null for an action, the state for a switch. `title`: the hover text. */
export type ToolSpec = {
  id: string;
  label: string;
  icon: string;
  group: string;
  pressed: boolean | null;
  title: string | null;
};

/** The picture that the tools read: the craft, its tree and the checks of the solve. */
export type Held = Pick<Session, "craft" | "tree" | "solve">;

/** What the view draws apart from the scene: the parts whose lattice came (a pod has none),
 *  and the names of the references that were read (a reference with an error, or not read
 *  yet, has no mesh). */
export type Drawn = {
  lattice: ReadonlySet<string>;
  references: ReadonlySet<string>;
};

/** What the view draws, from the scene (its parts), the lattices and the references of the
 *  session. */
export function drawnOf(
  scene: CraftScene | null,
  lattices: ReadonlyMap<string, LatticeData>,
  references: ReadonlyMap<string, ReferenceData>,
): Drawn {
  return {
    lattice: new Set(
      (scene?.parts ?? [])
        .filter((part) => lattices.has(part.name))
        .map((part) => part.name),
    ),
    references: new Set(
      [...references]
        .filter(([, reference]) => reference.arrays !== null)
        .map(([name]) => name),
    ),
  };
}

/** The prefix of the key of a reference in `craft.things` (protocol.ts). */
const REFERENCE = "references.";

/** The layer tools of one part: the layer, the label, the icon (the hinge lines have the
 *  drawing of a flap) and the hover words. The id of each tool is its layer. */
export const LAYER_TOOLS: readonly {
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

/** The view state that tells what a fit can show. `view`: what the view shows for the
 *  selection (view/show.ts, `shownOf`). */
type Shown = {
  scene: CraftScene | null;
  layers: Layers;
  drawn: Drawn;
  view: ShownLayers;
};

/** The view state of `selection`. */
function shownFor(
  selection: Selected,
  scene: CraftScene | null,
  layers: Layers,
  drawn: Drawn,
): Shown {
  const view = shownOf(
    scene,
    layers,
    { mass: massShown(selection) },
    selection.things,
  );
  return { scene, layers, drawn, view };
}

/** True when the thing `key` has a loft or a ghost that the view draws: a part of the scene or
 *  a reference that was read. A selected reference is drawn whatever its layer says
 *  (view/show.ts); a reference in a selected group only when its layer is on (`selected`
 *  false). */
function hasLoft(key: string, shown: Shown, selected: boolean): boolean {
  const { scene, layers, drawn } = shown;
  if (key.startsWith(REFERENCE)) {
    const name = key.slice(REFERENCE.length);
    return (
      drawn.references.has(name) && (selected || layers.referenceVisible(name))
    );
  }
  return scene?.parts.some((p) => p.name === key) ?? false;
}

/**
 * True when the view draws something of the thing `key` that a fit can show: a loft or a ghost
 * (`hasLoft`), the pivot of a frame of the scene, a shown mass mark.
 */
function isDrawn(key: string, shown: Shown, selected: boolean): boolean {
  const { scene, view } = shown;
  if (!view.allowed(key)) return false; // an eye of SOURCES hides it, or it is not of the tab
  if (frameOfThing(scene, key) !== undefined) return true;
  if (view.mass(key)) return true;
  return hasLoft(key, shown, selected);
}

/** The keys of the things of `node` and of the rows under it, depth first, each one time; a
 *  gate row gives the things that the gate checks. */
function thingsUnder(node: TreeNode, held: Held): string[] {
  const found = new Set<string>();
  const walk = (row: TreeNode) => {
    if (row.thing !== null) found.add(row.thing);
    if (row.gate !== null)
      for (const check of rowsOfGate(held.solve, row.gate, 0))
        if (check.thing !== null) found.add(check.thing);
    row.children.forEach(walk);
  };
  walk(node);
  return [...found];
}

/**
 * The things that Fit shows for the selection: the selected things, the things of the rows of
 * a selected group, or the parts that a selected gate checks; only those that the view draws
 * (an actuator, a source file, a reference with an error have nothing to fit to). Empty when
 * nothing is selected.
 */
export function fitTargets(
  selection: Selected,
  held: Held,
  scene: CraftScene | null,
  layers: Layers,
  drawn: Drawn,
): string[] {
  if (held.craft === null) return [];
  const shown = shownFor(selection, scene, layers, drawn);
  let things: string[] = [...selection.things];
  if (selection.gate !== null) {
    things = rowsOfGate(held.solve, selection.gate, 0).flatMap((check) =>
      check.thing === null ? [] : [check.thing],
    );
  } else if (selection.group !== null) {
    const { group } = selection;
    const row = firstNode(
      held.tree,
      (n) => n.group === group && n.inside === null,
    );
    things = row === null ? [] : thingsUnder(row, held);
  }
  const selected = selection.things.length > 0;
  return [...new Set(things)].filter((key) => isDrawn(key, shown, selected));
}

/** The one selected part with a loft, or null: its layers have switches in the ribbon. */
function partOf(things: readonly string[], scene: CraftScene | null) {
  if (things.length !== 1) return null;
  return scene?.parts.find((p) => p.name === things[0]) ?? null;
}

/** True when the selected things are the isolated things (in any order). */
function isIsolated(things: readonly string[], layers: Layers): boolean {
  const isolated = layers.isolated;
  if (isolated === null || isolated.length !== things.length) return false;
  return things.every((thing) => isolated.includes(thing));
}

/** The thing of the row Plant of the section LIVE (the server sends it: `live_tree`). */
export const PLANT_THING = "live.plant";

/** The switch of the calm-water plane on the row Plant of LIVE (design 8.3 of the live desk:
 *  "Water plane" in the ribbon of the Plant). */
function waterTool(layers: Layers): ToolSpec {
  return {
    id: "water",
    label: "Water plane",
    icon: "water",
    group: "Display",
    pressed: layers.visibleOf("water"),
    title: "Water plane: the calm-water plane of the plant",
  };
}

/**
 * The tools of the selection, in their order (design 9). A thing: Isolate when each selected
 * thing is a part with a loft or a reference that was read (a mass item, a radar and a
 * propeller have no loft: Isolate hides parts); Fit when the view draws something of the
 * selection. One part with a loft: the switches of its own layers too (the lattice only when
 * its lattice came, the hinge lines only when it has flaps: else the switch draws nothing),
 * then `As all` when the part has layer values of its own. A group or a gate: Fit when the
 * view draws something of its rows. The row Plant of LIVE: the switch Water plane, only while
 * the view draws a live pose (`live`: else the switch does nothing). Nothing selected, or no
 * craft: no tool.
 */
export function toolsOf(
  selection: Selected,
  held: Held,
  scene: CraftScene | null,
  layers: Layers,
  drawn: Drawn,
  live = false,
): ToolSpec[] {
  const craft = held.craft;
  if (craft === null) return [];
  const { things } = selection;
  if (things.length === 1 && things[0] === PLANT_THING)
    return live ? [waterTool(layers)] : [];
  // the tools act on all selected things: one thing is named, more are "the selection"
  const name =
    things.length === 1
      ? (craft.things[things[0]]?.label ?? displayName(things[0]))
      : null;
  const tools: ToolSpec[] = [];
  if (things.length > 0) {
    const shown = shownFor(selection, scene, layers, drawn);
    const isolable = things.every((thing) => hasLoft(thing, shown, true));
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
          : `Isolate: hide the parts other than ${name ?? "the selected things"}`,
      });
    }
  }
  if (fitTargets(selection, held, scene, layers, drawn).length > 0) {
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
    for (const { layer, label, icon, words } of LAYER_TOOLS) {
      if (layer === "lattice" && !drawn.lattice.has(part.name)) continue;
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
    // one click on a switch gives the part a value of its own for good: this is the way back
    if (Object.keys(layers.ofPart(part.name)).length > 0)
      tools.push({
        id: "as_all",
        label: "As all",
        icon: "layers",
        group: "Display",
        pressed: null,
        title: "Use the layers of all parts for this part",
      });
  }
  return tools;
}

/** The functions of the page that the tools run. `things`: the selected things now. */
export type ToolRun = {
  layers: Layers;
  things: () => readonly string[];
  fit: () => void;
};

/**
 * The action of each tool that `toolsOf` can give, by its id. A switch of a layer sets that
 * layer of the one selected part to the other state; Isolate isolates the selected things, or
 * shows all when it is pressed; As all clears the layer values of the part; Water plane sets
 * the layer water of all to the other state.
 */
export function actionsOf(
  run: ToolRun,
): Readonly<Record<string, (tool: ToolSpec) => void>> {
  const { layers } = run;
  const part = () => run.things()[0];
  return {
    isolate: (tool) =>
      tool.pressed ? layers.showAll() : layers.isolate(run.things()),
    fit: () => run.fit(),
    ...Object.fromEntries(
      LAYER_TOOLS.map(({ layer }) => [
        layer,
        (tool: ToolSpec) => layers.set(layer, !tool.pressed, part()),
      ]),
    ),
    as_all: () => layers.clearPart(part()),
    water: (tool) => layers.set("water", !tool.pressed),
  };
}

/**
 * The word at the left of the ribbon, in capitals, from the subject and the row of the
 * selection (the same as the panel card and the foot line): the kind of the selected thing
 * (shell.ts `subjectOf`; a flap gives `FLAP`, a point mass `POINT MASS`), `GATE` for a gate,
 * the label of a selected group, the kind of the row of a place inside a group (a value gives
 * `VALUE`). Null when nothing is selected (the header has the name of the craft), or when a
 * group has no row.
 */
export function kindWord(
  selection: Selected,
  subject: Subject | null,
  row: TreeNode | null,
): string | null {
  if (subject === null) return null;
  if (subject.thing !== null) return (subject.kind ?? "").toUpperCase();
  if (selection.gate !== null) return "GATE";
  if (row === null) return null;
  return (
    selection.inside === null ? row.label : kindText(row.icon)
  ).toUpperCase();
}

/** The title of the switch Editor at the right end of the ribbon: whether a pick of a thing in
 *  the tree or in the view shows its line in the editor of the person. */
export function followTitle(follow: boolean): string {
  return follow
    ? "Follow in the editor: on. A click on a thing shows its line in the editor"
    : "Follow in the editor: off";
}
