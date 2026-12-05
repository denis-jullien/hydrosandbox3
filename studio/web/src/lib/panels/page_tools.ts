// The tools that are always there (design 9 of the page redesign: Quick find lists each tool by
// name): the switch Editor of the ribbon, the tools of the bar of the view, the layers card and
// the key F9. Each one runs the same function as its control. The tools of the ribbon of the
// selection are in ribbon.ts.
// ViewBar.svelte draws the views of `VIEWS`.
import { keyOf, type ActionName } from "#lib/keys.ts";
import type { PresetName } from "#lib/view/camera.ts";

/** The views of the bar of the view: the preset, the label and the words of the button. */
export const VIEWS: readonly {
  name: PresetName;
  label: string;
  words: string;
}[] = [
  { name: "top", label: "Top", words: "Top: look down on the craft" },
  { name: "side", label: "Side", words: "Side: look from starboard" },
  { name: "front", label: "Front", words: "Front: look from ahead" },
  { name: "back", label: "Back", words: "Back: look from astern" },
  {
    name: "three_quarter",
    label: "3/4",
    words: "3/4: look from ahead, starboard and above",
  },
];

/** A tool that is always there: its id, its label, and the key of its action (`F9`), or
 *  null. */
export type PageTool = { id: string; label: string; key: string | null };

/** The key of `action` in words, or null. */
const key = (action: ActionName): string | null => keyOf(action);

/** The tools that are always there, in the order of Quick find. */
export const PAGE_TOOLS: readonly PageTool[] = [
  { id: "follow", label: "Follow in the editor", key: null },
  { id: "fit_all", label: "Fit all", key: null },
  ...VIEWS.map((view) => ({
    id: `view_${view.name}`,
    label: view.label,
    key: null,
  })),
  { id: "perspective", label: "Perspective", key: null },
  { id: "orthographic", label: "Orthographic", key: null },
  { id: "layers", label: "Layers", key: null },
  { id: "hide_cards", label: "Hide the cards", key: key("toggle_panels") },
];

/** The functions of the page that the tools run: the controls of the same name run them. */
export type PageRun = {
  /** The switch Editor: a pick shows its line in the editor, or not. */
  follow: () => void;
  /** The button Fit of the bar of the view. */
  fitAll: () => void;
  preset: (name: PresetName) => void;
  camera: (ortho: boolean) => void;
  /** The button Layers of the bar of the view: open the layers card. */
  layers: () => void;
  /** The key F9. */
  hideCards: () => void;
};

/** The action of each tool of `PAGE_TOOLS`, by its id. */
export function pageActionsOf(
  run: PageRun,
): Readonly<Record<string, () => void>> {
  return {
    follow: run.follow,
    fit_all: run.fitAll,
    ...Object.fromEntries(
      VIEWS.map((view) => [`view_${view.name}`, () => run.preset(view.name)]),
    ),
    perspective: () => run.camera(false),
    orthographic: () => run.camera(true),
    layers: run.layers,
    hide_cards: run.hideCards,
  };
}
