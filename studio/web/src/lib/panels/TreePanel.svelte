<script lang="ts">
  // The tree panel at the left (design 9.2): the seven steps of the work, each with its state
  // as a sign and a word and its count; a filter box at the top. A click on a node with a
  // thing selects that thing; a click on a step or a reference in error also shows its first
  // fault in the text (design 9.2).
  import Panel from "#lib/blocks/Panel.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tree, { type TreeNode as ShownNode } from "#lib/blocks/Tree.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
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
    /** The selected things. */
    things: readonly string[];
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    /** The ids of the nodes that a click on their label does not close (the steps in error:
     *  the click shows the fault). */
    keepOpen?: ReadonlySet<string>;
    ontoggle: (id: string, open: boolean) => void;
    onpick: (thing: string) => void;
    /** A click on the node `id` (a step or a reference), which has the state `error`. */
    onfault: (id: string) => void;
    small?: boolean;
    width?: number;
    maxHeight?: string;
  };
  let {
    title,
    tree,
    things,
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
  /** The node of the last click: a part is in the tree two times (Parts and Frames). */
  let clicked = $state<string | null>(null);

  const filtering = $derived(filter.trim() !== "");
  const shown = $derived(tree === null ? [] : filterTree(tree, filter));
  const nodes = $derived(shown.map((step) => display(step, true)));
  // while the filter acts, each node that holds a match is open
  const openNow = $derived(filtering ? new Set(branchIds(shown)) : open);
  const selected = $derived(
    tree === null ? null : nodeOfSelection(tree, things, clicked),
  );

  function display(node: TreeNode, step: boolean): ShownNode {
    const children = node.children.map((child) => display(child, false));
    return {
      id: node.id,
      label: labelOf(node, step),
      ...(children.length > 0 ? { children } : {}),
    };
  }

  function select(id: string) {
    if (tree === null) return;
    clicked = id;
    const node = findNode(tree, id);
    if (node?.thing) onpick(node.thing);
    const step = tree.some((s) => s.id === id);
    const reference = node?.thing?.startsWith("references.") === true;
    if (node?.state === "error" && (step || reference)) onfault(id);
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
