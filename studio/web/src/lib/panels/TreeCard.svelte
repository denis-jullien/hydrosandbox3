<script lang="ts">
  // The tree card at the left (design 7 of the page redesign): the two sections and their
  // groups as the server gives them, each row with its icon, its label and its mark; a filter
  // box at the top. A click on a row gives its id to the page: the page selects what the row
  // holds (a thing, a group, a gate), and shows the fault of a group in error. (The block Tree
  // opens and closes a row with rows below it at a click.)
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tree from "#lib/blocks/Tree.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import { branchIds, filterTree, rowsOf } from "./tree.ts";

  type Props = {
    /** The name of the craft, for the name of the tree. */
    craft: string;
    /** The tree of the craft with the groups of the references, or null before a craft. */
    tree: TreeNode[] | null;
    /** The id of the row of the selection, or null. */
    selected: string | null;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    /** The ids of the nodes that a click on their row does not close (the groups in error:
     *  the click shows the fault). */
    keepOpen?: ReadonlySet<string>;
    ontoggle: (id: string, open: boolean) => void;
    /** A click on the row `id`, or Enter on it. */
    onrow: (id: string) => void;
    small?: boolean;
    width?: number;
  };
  let {
    craft,
    tree,
    selected,
    open,
    keepOpen = new Set(),
    ontoggle,
    onrow,
    small = $bindable(false),
    width = $bindable(260),
  }: Props = $props();

  let filter = $state("");

  const filtering = $derived(filter.trim() !== "");
  const shown = $derived(tree === null ? [] : filterTree(tree, filter));
  const rows = $derived(rowsOf(shown));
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
    {#if tree === null}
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
          {keepOpen}
          onselect={onrow}
          ontoggle={toggle}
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
