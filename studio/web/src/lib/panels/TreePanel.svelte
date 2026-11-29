<script lang="ts">
  // The tree panel at the left (design 7 of the page redesign): the two sections and their
  // groups as the server gives them, each row with its icon, its label and its mark; a filter
  // box at the top. A row with a thing selects that thing; a group or a reference in error
  // also shows its first fault in the text, and a click on it does not close it. (The block
  // Tree opens and closes a row with rows below it at a click.)
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tree from "#lib/blocks/Tree.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import {
    branchIds,
    filterTree,
    findNode,
    nodeOfSelection,
    rowsOf,
    type Selected,
  } from "./tree.ts";

  type Props = {
    title: string;
    /** The tree of the craft with the groups of the references, or null before a craft. */
    tree: TreeNode[] | null;
    /** The selection of the page: its forms that a row shows. */
    selection: Selected;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    /** The ids of the nodes that a click on their row does not close (the groups in error:
     *  the click shows the fault). */
    keepOpen?: ReadonlySet<string>;
    ontoggle: (id: string, open: boolean) => void;
    /** A click on a row of a thing: the thing, with the place inside it (a flap). */
    onpick: (thing: string, inside: string | null) => void;
    /** A click on the node `id` (a group or a reference), which has the state `error`. */
    onfault: (id: string) => void;
    small?: boolean;
    width?: number;
    /** The largest height of the card (a CSS length); its body scrolls. */
    maxHeight?: string;
  };
  let {
    title,
    tree,
    selection,
    open,
    keepOpen = new Set(),
    ontoggle,
    onpick,
    onfault,
    small = $bindable(false),
    width = $bindable(260),
    maxHeight,
  }: Props = $props();

  let filter = $state("");
  /** The node of the last click: a thing can have more than one row (a foil and its flaps). */
  let clicked = $state<string | null>(null);

  const filtering = $derived(filter.trim() !== "");
  const shown = $derived(tree === null ? [] : filterTree(tree, filter));
  const rows = $derived(rowsOf(shown));
  // while the filter acts, each node that holds a match is open
  const openNow = $derived(filtering ? new Set(branchIds(shown)) : open);
  const selected = $derived(
    tree === null ? null : nodeOfSelection(tree, selection, clicked),
  );

  function select(id: string) {
    if (tree === null) return;
    clicked = id;
    const node = findNode(tree, id);
    if (node === null) return;
    if (node.thing) onpick(node.thing, node.inside);
    const faulty = node.icon === "group" || node.icon === "reference";
    if (node.state === "error" && faulty) onfault(id);
  }

  function toggle(id: string, isOpen: boolean) {
    if (!filtering) ontoggle(id, isOpen); // the filter opens nodes for its time only
  }
</script>

<div class="panel" data-panel="tree" style:max-height={maxHeight}>
  <Card {title} bind:small bind:width minWidth={220} maxWidth={560}>
    <div class="filter-box">
      <TextInput
        label="Filter the tree"
        value={filter}
        placeholder="Filter the tree"
        onchange={(value) => (filter = value)}
      />
    </div>
    {#if tree === null}
      <p class="words">
        <!-- the words beside the mark say it: a screen reader does not say it two times -->
        <span class="sign" aria-hidden="true"><Mark mark="busy" /></span>
        waiting for the craft
      </p>
    {:else if rows.length === 0}
      <p class="words">no row holds “{filter.trim()}”</p>
    {:else}
      <div class="rows">
        <Tree
          {rows}
          {selected}
          open={openNow}
          label={`The tree of ${title}`}
          {keepOpen}
          onselect={select}
          ontoggle={toggle}
        />
      </div>
    {/if}
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .panel {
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
  .rows {
    --tree-top: 38px;
    margin: 0 calc(-1 * var(--card-pad)) calc(-1 * var(--card-pad) + 4px);
  }
  .sign {
    display: inline-flex;
  }
  .words {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 4px 0;
    color: var(--panel-muted);
  }
</style>
