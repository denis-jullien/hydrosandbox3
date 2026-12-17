<script lang="ts">
  // The tree card at the left (design 7 of the page redesign): the four sections and their
  // rows as the server gives them, and the fifth section LIVE after them (the shell joins it,
  // panels/tree.ts `withLive`), each row with its icon, its label and its mark; a filter
  // box at the top. Before the first craft it says that it waits, or the error of the band. A
  // click on a row gives its id to the page: the page selects what the row holds (a thing, a
  // group, a gate). (The block Tree opens a closed row with rows below it at a click; its
  // chevron opens and closes it.) A row of SOURCES has an eye (`eyeOf`, `oneye`) and the mark ▣
  // of a file that a part is built from; it waits (`busy`) while the picture of a change of its
  // file is made (`picture`); a double click or its key O opens the tab of its file (`onopen`).
  // The page owns the open rows, the eyes and the text of the filter.
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tree from "#lib/blocks/Tree.svelte";
  import type { PictureMessage, TreeNode } from "#lib/link/protocol.ts";
  import type { BandLine } from "./shell.ts";
  import { branchIds, filterTree, rowsOf } from "./tree.ts";

  type Props = {
    /** The name of the craft, for the name of the tree. */
    craft: string;
    /** The tree of the craft, or null before a craft. */
    tree: TreeNode[] | null;
    /** The line of the band for the error when there is no craft (shell.ts `bandLine`), or
     *  null. */
    fault: BandLine | null;
    /** The id of the row of the selection, or null. */
    selected: string | null;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    ontoggle: (id: string, open: boolean) => void;
    /** A click on the row `id`, or Enter on it. */
    onrow: (id: string) => void;
    /** The last picture: a row of SOURCES whose file it names waits while it is made. */
    picture?: PictureMessage | null;
    /** The eye of the row `id` (null: no eye). */
    eyeOf?: (id: string) => boolean | null;
    /** A click on the eye of the row `id`. */
    oneye?: (id: string, on: boolean) => void;
    /** A double click on the row `id` (`byKey` false), or its key O (`byKey` true). */
    onopen?: (id: string, byKey: boolean) => void;
    /** The text of the filter. */
    filter?: string;
    small?: boolean;
    width?: number;
  };
  let {
    craft,
    tree,
    fault,
    selected,
    open,
    ontoggle,
    onrow,
    picture = null,
    eyeOf = () => null,
    oneye,
    onopen,
    filter = $bindable(""),
    small = $bindable(false),
    width = $bindable(260),
  }: Props = $props();

  const filtering = $derived(filter.trim() !== "");
  const shown = $derived(tree === null ? [] : filterTree(tree, filter));
  const rows = $derived(rowsOf(shown, picture, eyeOf));
  // while the filter acts, each node that holds a match is open
  const openNow = $derived(filtering ? new Set(branchIds(shown)) : open);

  function toggle(id: string, isOpen: boolean) {
    if (!filtering) ontoggle(id, isOpen); // the filter opens nodes for its time only
  }
</script>

<div class="tree-card" data-panel="tree">
  <Card title="Tree" bind:small bind:width minWidth={220} maxWidth={560}>
    <div class="filter-box">
      <TextInput
        label="Filter the tree"
        value={filter}
        placeholder="Filter the tree"
        onchange={(value) => (filter = value)}
      />
    </div>
    {#if tree === null && fault !== null}
      <p class="tree-words">
        <span class="tree-sign" aria-hidden="true"><Mark mark="fault" /></span>
        {fault.text}
      </p>
    {:else if tree === null}
      <p class="tree-words">
        <!-- the words beside the mark say it: a screen reader does not say it two times -->
        <span class="tree-sign" aria-hidden="true"><Mark mark="busy" /></span>
        waiting for the craft
      </p>
    {:else if rows.length === 0}
      <p class="tree-words">no row holds “{filter.trim()}”</p>
    {:else}
      <div class="tree-rows">
        <Tree
          {rows}
          {selected}
          open={openNow}
          label={`The tree of ${craft}`}
          onselect={onrow}
          ontoggle={toggle}
          {onopen}
          {oneye}
        />
      </div>
    {/if}
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .tree-card {
    flex: 0 1 auto;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .filter-box {
    /* It stays at the top of the body and covers the space above the body too (8 px): the
       place of a sticky box counts from the content edge of the box that scrolls. */
    position: sticky;
    top: -8px;
    z-index: 1;
    margin-top: -8px;
    padding: 8px 0 6px;
    background: var(--panel-background);
  }
  /* a row goes from edge to edge of the card; a row that comes into view stays below the
     filter (control 24 px, 8 px above and 6 px below it) */
  .tree-rows {
    --tree-top: 38px;
    margin: 0 calc(-1 * var(--card-pad)) calc(-1 * var(--card-pad) + 4px);
  }
  .tree-sign {
    display: inline-flex;
  }
  .tree-words {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 4px 0;
    color: var(--panel-muted);
  }
</style>
