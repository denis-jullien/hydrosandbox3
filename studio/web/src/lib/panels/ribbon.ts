// The tools of the ribbon (design 9 of the page redesign) as data: which tools the selection
// has, their state, the action of each, and the word at the left of the ribbon. The rules read
// only what the page holds (the selection, the craft, the scene of the tab, the layers, what
// the view draws): a part with a loft is a part of `scene.parts`; a part has a lattice when its
// arrays have one; a reference is drawn when it was read; a reference is a thing with the
// prefix of its key; a frame is a frame of the scene of the tab (view/tab_scene.ts,
// `frameOfThing`); a mass mark (of the body, a point mass, a radar, a propeller) is drawn
// when the one rule of the view says so (view/show.ts, `shownOf`), and a shaft when the disc of
// one of its propellers is. Ribbon.svelte draws the tools; Workbench.svelte gives the functions
// of the page to `actionsOf`.
import { keyOf } from "#lib/keys.ts";
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import type { PartData, ReferenceData } from "#lib/link/session.svelte.ts";
import type { LayerName, Layers } from "#lib/state/layers.svelte.ts";
import { drivenPropellers } from "#lib/view/sets.ts";
import { shownOf, type ShownLayers } from "#lib/view/show.ts";
import { frameOfThing, type TabScene } from "#lib/view/tab_scene.ts";
import { kindText, type Subject } from "./shell.ts";
import { displayName, rowsOfGate } from "./thing.ts";
import { firstNode, massShown, type Selected } from "./tree.ts";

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

/** What the view draws apart from the scene: the parts whose arrays have a lattice (a pod has
 *  none), and the names of the references that were read (a reference with an error, or not
 *  read yet, has no mesh). */
export type Drawn = {
  lattice: ReadonlySet<string>;
  references: ReadonlySet<string>;
};

/** What the view of a tab draws, from the scene of the tab (its parts, each with the part of
 *  the craft whose arrays it draws: `scene.craftParts`), the part arrays and the references
 *  of the session. */
export function drawnOf(
  scene: TabScene | null,
  parts: ReadonlyMap<string, PartData>,
  references: ReadonlyMap<string, ReferenceData>,
): Drawn {
  const arrays = (name: string) => {
    const craft = scene?.craftParts.get(name);
    return craft === undefined ? undefined : parts.get(craft.name)?.arrays;
  };
  return {
    lattice: new Set(
      (scene?.parts ?? [])
        .filter((part) => arrays(part.name)?.lattice_corners !== undefined)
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
  scene: TabScene | null;
  layers: Layers;
  drawn: Drawn;
  view: ShownLayers;
};

/** The view state of `selection`. */
function shownFor(
  selection: Selected,
  scene: TabScene | null,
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
 * (`hasLoft`), the pivot of a frame of the scene, a shown mass mark, the shown disc of a
 * propeller that a shaft drives.
 */
function isDrawn(key: string, shown: Shown, selected: boolean): boolean {
  const { scene, view } = shown;
  if (frameOfThing(scene, key) !== undefined) return true;
  if (view.mass(key)) return true;
  if (drivenPropellers(scene, key).some((p) => view.mass(p))) return true;
  return hasLoft(key, shown, selected);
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
 * (a servo, a shaft, a value, a reference with an error have nothing to fit to). Empty when
 * nothing is selected.
 */
export function fitTargets(
  selection: Selected,
  craft: CraftMessage | null,
  scene: TabScene | null,
  layers: Layers,
  drawn: Drawn,
): string[] {
  if (craft === null) return [];
  const shown = shownFor(selection, scene, layers, drawn);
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
  const selected = selection.things.length > 0;
  return [...new Set(held)].filter((key) => isDrawn(key, shown, selected));
}

/** The one selected part with a loft, or null: its layers have switches in the ribbon. */
function partOf(things: readonly string[], scene: TabScene | null) {
  if (things.length !== 1) return null;
  return scene?.parts.find((p) => p.name === things[0]) ?? null;
}

/** True when the selected things are the isolated things (in any order). */
function isIsolated(things: readonly string[], layers: Layers): boolean {
  const isolated = layers.isolated;
  if (isolated === null || isolated.length !== things.length) return false;
  return things.every((thing) => isolated.includes(thing));
}

/** What the tab gives the ribbon: `inPiece`, true in a piece tab (no `Isolate`); `open`, in
 *  the craft tab the `use` of the piece that the selection can open in a tab (tabs.ts
 *  `pieceOf`), else null; `final`, in a piece tab the thing of the craft that `Show in craft`
 *  selects (tabs.ts `finalOf` of the first selected thing), else null: no `Show in craft`. */
export type TabTools = {
  inPiece: boolean;
  open: string | null;
  final: string | null;
};

/** The craft tab with a selection that opens no tab. */
export const CRAFT_TOOLS: TabTools = {
  inPiece: false,
  open: null,
  final: null,
};

/**
 * The tools of the selection, in their order (design 9; design 9 of the piece tabs). A thing:
 * Show text; in a piece tab, Show in craft when the thing has a copy in the craft (it selects
 * the copy as written in the craft tab: `tab.final`);
 * in the craft tab, Isolate when each
 * selected thing is a part with a loft or a reference that was read (a mass item, a radar, a
 * propeller and a shaft have no loft: Isolate hides parts); Fit when the view draws something
 * of the selection. One part with a loft: the switches of its own layers too (the
 * lattice only when its arrays have one, the hinge lines only when it has flaps: else the
 * switch draws nothing), then `As all` when the part has layer values of its own. A group or a
 * gate: Fit when the view draws something of its rows. In the craft tab, `Open in tab` after
 * Fit when the selection (a thing, or a piece row with nothing selected) is of a piece of the
 * craft (`tab.open`). Nothing selected, or no craft: no tool.
 */
export function toolsOf(
  selection: Selected,
  craft: CraftMessage | null,
  scene: TabScene | null,
  layers: Layers,
  drawn: Drawn,
  tab: TabTools = CRAFT_TOOLS,
): ToolSpec[] {
  if (craft === null) return [];
  const { things } = selection;
  // the tools act on all selected things: one thing is named, more are "the selection"
  // the name on the screen: the written name of a thing of a piece (`scene.names`)
  const nameOf = (thing: string) =>
    scene?.names.get(thing) ?? displayName(thing);
  const name = things.length === 1 ? nameOf(things[0]) : null;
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
    if (tab.inPiece && tab.final !== null)
      tools.push({
        id: "show_in_craft",
        label: "Show in craft",
        icon: "show_in_craft",
        group: "Thing",
        pressed: null,
        title: "Show in craft: select the copy as written in the craft tab",
      });
    const shown = shownFor(selection, scene, layers, drawn);
    const isolable =
      !tab.inPiece && things.every((thing) => hasLoft(thing, shown, true));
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
  if (fitTargets(selection, craft, scene, layers, drawn).length > 0) {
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
  if (!tab.inPiece && tab.open !== null)
    tools.push({
      id: "open_in_tab",
      label: "Open in tab",
      icon: "open_tab",
      group: "Thing",
      pressed: null,
      title: `Open in tab: work on the piece ${tab.open} alone`,
    });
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
        title: `${words} of ${nameOf(part.name)}`,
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

/** The functions of the page that the tools run. `things`: the selected things now.
 *  `openInTab`: open the tab of the piece of the selection; `showInCraft`: go to the craft
 *  tab with the copy as written selected. */
export type ToolRun = {
  layers: Layers;
  things: () => readonly string[];
  showText: () => void;
  fit: () => void;
  openInTab: () => void;
  showInCraft: () => void;
};

/**
 * The action of each tool that `toolsOf` can give, by its id. A switch of a layer sets that
 * layer of the one selected part to the other state; Isolate isolates the selected things, or
 * shows all when it is pressed; As all clears the layer values of the part.
 */
export function actionsOf(
  run: ToolRun,
): Readonly<Record<string, (tool: ToolSpec) => void>> {
  const { layers } = run;
  const part = () => run.things()[0];
  return {
    show_text: () => run.showText(),
    show_in_craft: () => run.showInCraft(),
    open_in_tab: () => run.openInTab(),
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
