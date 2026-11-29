<script lang="ts">
  // The tree panel at the left (design 7 of the page redesign): the two sections and their
  // groups as the server gives them, each row with its label; a filter box at the top. A click
  // on a row with a thing selects that thing; a click on a group or a reference in error also
  // shows its first fault in the text. (The icons and the marks come with the blocks of the
  // page redesign.)
  import Panel from "#lib/blocks/Panel.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tree, { type TreeNode as ShownNode } from "#lib/blocks/Tree.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import {
    branchIds,
    filterTree,
    findNode,
    labelOf,
    nodeOfSelection,
  } from "./tree.ts";

  type Props = {
    title: string;
    /** The tree of the craft with the groups of the references, or null before a craft. */
    tree: TreeNode[] | null;
    /** The selection of the page: its forms that a row shows. */
    selection: Pick<Selection, "things" | "inside" | "group" | "gate">;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    /** The ids of the nodes that a click on their label does not close (the groups in error:
     *  the click shows the fault). */
    keepOpen?: ReadonlySet<string>;
    ontoggle: (id: string, open: boolean) => void;
    /** A click on a row of a thing: the thing, with the place inside it (a flap). */
    onpick: (thing: string, inside: string | null) => void;
    /** A click on the node `id` (a group or a reference), which has the state `error`. */
    onfault: (id: string) => void;
    small?: boolean;
    width?: number;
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
    width = $bindable(320),
    maxHeight,
  }: Props = $props();

  let filter = $state("");
  /** The node of the last click: a thing can have more than one row (a foil and its flaps). */
  let clicked = $state<string | null>(null);

  const filtering = $derived(filter.trim() !== "");
  const shown = $derived(tree === null ? [] : filterTree(tree, filter));
  const nodes = $derived(shown.map(display));
  // while the filter acts, each node that holds a match is open
  const openNow = $derived(filtering ? new Set(branchIds(shown)) : open);
  const selected = $derived(
    tree === null ? null : nodeOfSelection(tree, selection, clicked),
  );

  function display(node: TreeNode): ShownNode {
    const children = node.children.map(display);
    return {
      id: node.id,
      label: labelOf(node),
      ...(children.length > 0 ? { children } : {}),
    };
  }

  function select(id: string) {
    if (tree === null) return;
    clicked = id;
    const node = findNode(tree, id);
    if (node?.thing) onpick(node.thing, node.inside);
    const faulty = node?.icon === "group" || node?.icon === "reference";
    if (node?.state === "error" && faulty) onfault(id);
  }

  function toggle(id: string, isOpen: boolean) {
    if (!filtering) ontoggle(id, isOpen); // the filter opens nodes for its time only
  }
</script>

<Panel
  {title}
  name="tree"
  bind:small
  bind:width
  minWidth={220}
  maxWidth={560}
  {maxHeight}
>
  <div class="filter">
    <TextInput
      label="Filter the tree"
      value={filter}
      placeholder="a name or a part of it"
      onchange={(value) => (filter = value)}
    />
  </div>
  {#if tree === null}
    <p class="words">◷ waiting for the craft</p>
  {:else if nodes.length === 0}
    <p class="words">no node holds “{filter.trim()}”</p>
  {:else}
    <Tree
      {nodes}
      {selected}
      open={openNow}
      {keepOpen}
      onselect={select}
      ontoggle={toggle}
    />
  {/if}
</Panel>

<style>
  .filter {
    position: sticky;
    top: 0;
    z-index: 1;
    padding-bottom: 6px;
    background: var(--panel-background);
  }
  .words {
    margin: 4px 0;
    color: var(--panel-muted);
  }
</style>
