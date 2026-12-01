// The tabs of the page (design 6.1 and 7.3 of the piece tabs): the craft tab, and one tab for
// each piece (a `use` entry of the top file) that the person opens. Each tab has its own state
// of the work: the selection, the layers and the isolation, the open rows and the filter of the
// tree, the text card with its open file and the place of each file, and the view (the camera
// when the tab was left). The session, the jobs, the hover, the small groups of the panel, the
// state chip, Quick find, F9 and the text errors stay one for the page.
//
// Each consumer reads `tabs.active.<part>` at the time of use: a consumer that keeps the
// selection of one tab does not see a change of tab.
//
// The stage is the one owner of the camera. `Tabs` does not know the stage: the page gives it a
// `TabView` (`wire`). A change of tab keeps the view of the tab that is left and gives the stage
// the view of the tab that is entered, or null: the first view of that tab (first_view.ts).
//
// The browser keeps the list of the open piece tabs and the active tab for each top file
// (`PersistedState` of runed, key `studio.tabs.<folder>/<top>`): only the `use` names and the id
// of the active tab, no camera and no selection. A tab whose piece the craft does not have
// closes when a craft with no error comes (`take`, `keepPieces`).
import { PersistedState } from "runed";
import { untrack } from "svelte";
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import { keysOfTree } from "#lib/panels/tree.ts";
import type { ViewState } from "#lib/view/camera.ts";
import { Layers } from "./layers.svelte.ts";
import { Selection } from "./selection.svelte.ts";
import { TextFocus } from "./text.svelte.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

/** The id of the craft tab. */
export const CRAFT_TAB = "craft";

/** The id of the tab of the piece `use`. */
export const pieceTab = (use: string): string => `piece:${use}`;

/** What a tab shows: the tree and the things of the craft, or of its piece. */
type Source = { tree: TreeNode[]; things: Record<string, unknown> };

/** The state of the work in one tab. */
export class TabState {
  /** `craft`, or `piece:<use>`. */
  readonly id: string;
  /** The `use` name of the piece, or null for the craft tab. */
  readonly use: string | null;
  readonly selection = new Selection();
  /** The layers; a reference is off at the start in a piece tab (design 6.2). */
  readonly layers: Layers;
  /** The open rows of the tree. */
  readonly treeOpen = new TreeOpen();
  /** The text of the filter of the tree. */
  filter = $state("");
  /** The row of the last click in the tree: a thing can have more than one row (a foil and its
   *  flaps). */
  clicked = $state<string | null>(null);
  /** The count of the acts of the selection (`Selection.acts`) at the last click in the tree: a
   *  piece row is the row of the selection while the selection is empty and has no act after
   *  the click (a piece row selects nothing). */
  clickedActs = $state(0);
  /** The text card: open or not, the open file and the place of each file. */
  readonly text = new TextFocus();
  /** The camera when the tab was left; null before its first view. Nothing draws it. */
  view: ViewState | null = null;

  constructor(use: string | null) {
    this.use = use;
    this.id = use === null ? CRAFT_TAB : pieceTab(use);
    this.layers = new Layers(use === null);
  }

  /** A new craft: keep the selection and the isolation of what `source` (the tree and the
   *  things of this tab) still has, and the open rows of its tree. Null: no craft. */
  take(source: Source | null, builds: boolean): void {
    const names = Object.keys(source?.things ?? {});
    const { groups, gates, places } = keysOfTree(source?.tree ?? []);
    this.selection.keep(names, groups, gates, places);
    this.layers.keepIsolated(names);
    if (source !== null) this.treeOpen.take(source.tree, builds);
  }
}

/** The stage as the tabs see it. `now`: the view now, or null while the first view of the
 *  active tab is open (first_view.ts: the camera is not yet the fit of all, or the person did
 *  not move it yet); a tab left then gets its first view again. `enter`: give the stage the
 *  view of the tab that is entered (null: the first view of that tab). */
export type TabView = {
  now(): ViewState | null;
  enter(view: ViewState | null): void;
};

/** What the browser keeps: the `use` names of the open piece tabs, and the id of the active
 *  tab. */
type Stored = { open: string[]; active: string };

const NOTHING_STORED: Stored = { open: [], active: CRAFT_TAB };

/** The stored value when it has the right form, else null. */
function storedOf(value: unknown): Stored | null {
  if (typeof value !== "object" || value === null) return null;
  const { open, active } = value as Record<string, unknown>;
  if (!Array.isArray(open) || typeof active !== "string") return null;
  if (!open.every((use) => typeof use === "string")) return null;
  return { open: [...open], active };
}

/** The store of the key `key`, or null when the browser has no storage that works (a storage
 *  that the browser refuses throws). No sync between windows: two windows of one craft keep
 *  their own tabs, and the last change is kept for the next load. */
function storeOf(key: string): PersistedState<Stored> | null {
  try {
    // the window is given: runed finds it only in a build for the browser
    const window =
      typeof globalThis.window === "undefined" ? undefined : globalThis.window;
    return new PersistedState<Stored>(key, NOTHING_STORED, {
      syncTabs: false,
      window,
    });
  } catch {
    return null;
  }
}

/** The tree and the things of `tab` in `craft`; null when the craft has not its piece. */
function sourceOf(tab: TabState, craft: CraftMessage): Source | null {
  if (tab.use === null) return craft;
  return craft.pieces.find((piece) => piece.use === tab.use) ?? null;
}

export class Tabs {
  readonly #craftTab = new TabState(null);
  #list = $state.raw<TabState[]>([this.#craftTab]);
  #active = $state.raw<TabState>(this.#craftTab);
  /** The stage, when the 3-D view started. */
  #view: TabView | null = null;
  /** The key of the stored list (from the session), or null before the session. */
  #key: string | null = null;
  #store: PersistedState<Stored> | null = null;
  /** The last craft, or null: a tab that opens takes it at once. */
  #craft: CraftMessage | null = null;

  /** The tabs, the craft tab first. */
  get list(): readonly TabState[] {
    return this.#list;
  }

  get active(): TabState {
    return this.#active;
  }

  /** Give the tabs the stage. The result takes it back. */
  wire(view: TabView): () => void {
    this.#view = view;
    return () => {
      if (this.#view === view) this.#view = null;
    };
  }

  /** Open the tab of the piece `use` (or find it) and go to it. */
  open(use: string): TabState {
    const tab = this.#add(use);
    this.go(tab.id);
    return tab;
  }

  /** Go to the tab `id`: the stage gives its view to the tab that is left, and gets the view of
   *  the tab that is entered. The active tab, or an id of no tab: nothing. */
  go(id: string): void {
    const next = this.#list.find((tab) => tab.id === id);
    if (next === undefined || next === this.#active) return;
    if (this.#view !== null) this.#active.view = this.#view.now();
    this.#enter(next);
    this.#save();
  }

  /** Close the tab `id`. The craft tab does not close. The active tab: the craft tab is
   *  entered. */
  close(id: string): void {
    if (id === CRAFT_TAB) return;
    const tab = this.#list.find((each) => each.id === id);
    if (tab === undefined) return;
    this.#drop([tab]);
    this.#save();
  }

  /** Close each tab whose piece is not in `uses` (the `use` names of the craft). The result:
   *  the `use` names of the tabs that closed, in the order of the tabs. */
  keepPieces(uses: Iterable<string>): string[] {
    const have = new Set(uses);
    const gone = this.#list.filter(
      (tab) => tab.use !== null && !have.has(tab.use),
    );
    this.#drop(gone);
    if (gone.length > 0) this.#save();
    return gone.map((tab) => tab.use!);
  }

  /** A new craft (null: none yet): close the tabs whose piece went (`keepPieces`), and in each
   *  tab keep what the craft still has (`TabState.take`). Only a craft with no error at all
   *  closes a tab: no error of the text, of the build or of the mesh (the message does not
   *  tell a text error from a failure). A text with an error can have no piece (a YAML error
   *  in the top file); the tab of a piece that the craft has not keeps its state until the
   *  craft builds and its mesh is good. The result: the `use` names of the tabs that closed;
   *  they are also in `gone`. */
  take(craft: CraftMessage | null): string[] {
    this.#craft = craft;
    const good = craft !== null && craft.errors.length === 0;
    const gone = good ? this.keepPieces(craft.pieces.map((p) => p.use)) : [];
    if (gone.length > 0) this.gone = gone;
    for (const tab of this.#list) this.#takeCraft(tab);
    return gone;
  }

  /** The `use` names of the tabs that the last craft closed because their piece went: the foot
   *  line says it one time. Empty after `forgetGone`. */
  gone = $state.raw<readonly string[]>([]);

  /** The person acted: the foot line no longer says which tabs closed. */
  forgetGone(): void {
    if (this.gone.length > 0) this.gone = [];
  }

  /** Keep the list of the open tabs under `key` (`studio.tabs.<folder>/<top>`), and show the
   *  list that the browser kept for it. The same key again (a new session message of the same
   *  top file) changes nothing. A new key: the piece tabs of the last key close with no line
   *  in the foot (they stay in its storage and come back with their craft). */
  remember(key: string): void {
    if (key === this.#key) return;
    this.#key = key;
    this.#store = null; // the close below does not write in the storage of the last key
    // the craft of the last key is not that of the new key: a kept tab of the new key waits
    // for its own craft
    this.#craft = null;
    // a kept view is a camera of the last craft: each tab gets the first view of the new one
    for (const tab of this.#list) tab.view = null;
    this.#drop(this.#list.filter((tab) => tab.use !== null));
    this.#store = storeOf(key);
    const stored = storedOf(this.#store?.current) ?? NOTHING_STORED;
    for (const use of stored.open) this.#add(use);
    this.go(stored.active);
  }

  /** The tab of `use`: the one that is open, else a new one at the end. */
  #add(use: string): TabState {
    const id = pieceTab(use);
    const open = this.#list.find((tab) => tab.id === id);
    if (open !== undefined) return open;
    const tab = new TabState(use);
    this.#takeCraft(tab);
    this.#list = [...this.#list, tab];
    return tab;
  }

  #takeCraft(tab: TabState): void {
    const craft = this.#craft;
    if (craft === null) return tab.take(null, false);
    const source = sourceOf(tab, craft);
    // the piece is not in this craft (it has an error, so `take` closed no tab): the tab keeps
    // its state for it
    if (source === null && tab.use !== null) return;
    tab.take(source, craft.vessel !== null);
  }

  /** Take `tabs` out; when the active tab is one of them, the craft tab is entered. */
  #drop(tabs: readonly TabState[]): void {
    if (tabs.length === 0) return;
    this.#list = this.#list.filter((tab) => !tabs.includes(tab));
    if (tabs.includes(this.#active)) this.#enter(this.#craftTab);
  }

  #enter(tab: TabState): void {
    this.#active = tab;
    this.#view?.enter(tab.view);
  }

  /** Write the list and the active tab in the storage of the key (none before the session). */
  #save(): void {
    if (this.#store === null) return;
    this.#store.current = {
      open: this.#list.flatMap((tab) => (tab.use === null ? [] : [tab.use])),
      active: this.#active.id,
    };
  }
}

/**
 * Call `act` at each act of the person on the selection of the active tab (`Selection.acts`):
 * a select, a clear, a place of the cursor in the text. `selectionNow` gives the selection of
 * the active tab at each run (`() => tabs.active.selection`). A change of tab is not an act.
 * Call it where an effect can be made (the script of a component).
 */
export function watchActs(
  selectionNow: () => Selection,
  act: (selection: Selection) => void,
): void {
  let last: Selection | null = null;
  let acts = 0;
  $effect(() => {
    const selection = selectionNow();
    const now = selection.acts;
    const same = selection === last;
    last = selection;
    if (same && now === acts) return;
    acts = now;
    if (same) untrack(() => act(selection));
  });
}
