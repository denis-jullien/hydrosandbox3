// The state of the work of a tab of the page (state/tabs.svelte.ts): the selection, the layers
// and the isolation, the eyes of SOURCES, the open rows and the filter of the tree, the row of
// the last click in the tree, the camera when the tab was left, the code card, and whether the
// parameters card is small. The code card and the parameters card are of the craft: the page
// reads them of the work of the craft tab only. The session, the jobs, the hover, the small
// groups of the panel, the state chip, Quick find and F9 are apart.
import { untrack } from "svelte";
import { errorLine } from "#lib/code/lines.ts";
import type {
  CodeMessage,
  CraftMessage,
  ErrorMessage,
  PictureMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { Session } from "#lib/link/session.svelte.ts";
import { findNode, keysOfTree } from "#lib/panels/tree.ts";
import type { ViewState } from "#lib/view/camera.ts";
import { Layers } from "./layers.svelte.ts";
import { Selection } from "./selection.svelte.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

/**
 * What the page asks of the code card (panels/CodeCard.svelte). The card is closed at the
 * start. F8, the switch of the ribbon, the tool Code and Show code ask to go to the line of the
 * selected thing; an error on a line of the craft file asks to go to the error. Each of them
 * opens the card. An error opens it one time: a person who closes the card while the same error
 * stays does not get it again (also when the same save comes again, and when a new link gives
 * the held error again). Another error opens it again, and so does the same error after a
 * picture with a shape that is later than the error (the rule by which the session clears its
 * error).
 */
export class CodeFocus {
  /** True when the code card is in the page. */
  open = $state(false);
  /** True when the code card is small (its title only). */
  small = $state(false);
  /** A new value asks the card to scroll to the line of `to`, also when the selection did not
   *  change. */
  asked = $state(0);
  /** What the last ask goes to: the line of the selected thing, or the line of the error. */
  to = $state<"selection" | "error">("selection");
  /** The key of the last error that has a line in the craft file and the number of its
   *  picture, or null. */
  private error: { key: string; picture: number } | null = null;

  /** Open the card whole at the line of the selected thing. */
  show(): void {
    this.ask("selection");
  }

  close(): void {
    this.open = false;
  }

  /** The error of the band and the text of the card now: a new error on a line of the craft
   *  file opens the card at that line (one time for each error: its file, its line and its
   *  message). No error (a new link clears the error before the held error comes again) and an
   *  error with no line in the craft file change nothing. */
  takeError(error: ErrorMessage | null, code: CodeMessage | null): void {
    const line = errorLine(error, code);
    if (error === null || line === null) return;
    const key = JSON.stringify([error.file, line, error.message]);
    const known = this.error?.key === key;
    this.error = { key, picture: error.picture };
    if (!known) this.ask("error");
  }

  /** The picture now: a picture with its shape that is later than the known error forgets the
   *  error, so that the same error opens the card again. */
  takePicture(picture: PictureMessage | null): void {
    if (
      picture !== null &&
      this.error !== null &&
      (picture.state === "shape" || picture.state === "complete") &&
      picture.picture > this.error.picture
    )
      this.error = null;
  }

  private ask(to: "selection" | "error"): void {
    this.open = true;
    this.small = false;
    this.to = to;
    this.asked += 1;
  }
}

export class Work {
  /** The shown path of the source file of the tab, or null: the craft tab. */
  readonly file: string | null;
  readonly selection = new Selection();
  readonly layers = new Layers();
  /** The open rows of the tree. */
  readonly treeOpen = new TreeOpen();
  /** The text of the filter of the tree. */
  filter = $state("");
  /** The row of the last click in the tree: a thing can have more than one row (a foil and its
   *  flaps). */
  clicked = $state<string | null>(null);
  /** The code card: open or closed, small, and what it goes to. */
  readonly code = new CodeFocus();
  /** True when the parameters card is small (its title only). */
  paramsSmall = $state(false);
  /** The camera when the tab was left; null before its first view. Nothing draws it. */
  view: ViewState | null = null;

  /** `file`: the shown path of the source file of a tab of a file (null: the craft tab). */
  constructor(file: string | null = null) {
    this.file = file;
  }

  /** A new picture: its craft and its tree. Keep the selection and the isolation of what it
   *  still has, the eyes, and the open rows of its tree; the tab of a file shows the things of
   *  its row of SOURCES (`Layers.only`). A failed load sends no craft and no tree: the
   *  selection, the isolation and the open rows stay. */
  take(craft: CraftMessage, tree: TreeNode[]): void {
    const names = Object.keys(craft.things);
    const { groups, gates, places } = keysOfTree(tree);
    this.selection.keep(names, groups, gates, places);
    this.layers.keepIsolated(names);
    this.layers.takeShows(tree);
    if (this.file !== null)
      this.layers.only = findNode(tree, `files/${this.file}`)?.shows ?? [];
    this.treeOpen.take(tree);
  }
}

/**
 * Call `work.take` at each new picture of `session`: its tree comes just after its craft. A
 * failed load sends neither: the selection, the isolation and the open rows stay. `work` is a
 * `Work` or the tabs of the page. `taken` runs after each take. Call it where an effect can be
 * made (the script of a component).
 */
export function takePictures(
  session: Pick<Session, "craft" | "tree">,
  work: Pick<Work, "take">,
  taken: () => void = () => {},
): void {
  $effect(() => {
    const tree = session.tree;
    untrack(() => {
      const craft = session.craft;
      if (craft === null) return;
      work.take(craft, tree);
      taken();
    });
  });
}

/**
 * Call `act` at each act of the person on the selection (`Selection.acts`): a select or a
 * clear. `selectionNow` gives the selection at each run (`() => work.selection`). A new craft
 * that drops a selected thing is not an act. Call it where an effect can be made (the script
 * of a component).
 */
export function watchActs(
  selectionNow: () => Selection,
  act: (selection: Selection) => void,
): void {
  let acts: number | null = null;
  $effect(() => {
    const selection = selectionNow();
    const now = selection.acts;
    if (now === acts) return;
    const first = acts === null;
    acts = now;
    if (!first) untrack(() => act(selection));
  });
}
