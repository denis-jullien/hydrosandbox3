<script lang="ts" module>
  export type TreeNode = { id: string; label: string; children?: TreeNode[] };
</script>

<script lang="ts">
  // A tree on SvTree of @svgrid/grid. SvTree selects on a click of a label and opens a node
  // only with its arrow or a key. Here a click on the label of a node with children also
  // opens or closes it: this block sends the WAI-ARIA key of the tree (right: open, left: close)
  // to the row that the click selected. A click on the label of a node of `keepOpen` only
  // opens it (its arrow and the keys still close it). A label wraps: no word is cut. The
  // selected row is scrolled into view when the selection changes.
  //
  // The open nodes. SvTree reads its open nodes one time and then keeps them itself; it tells
  // each change with `onToggle`. This block keeps a copy of them. When the page gives open
  // nodes that differ from that copy (a new fault opens a group, the filter opens all), the
  // block makes SvTree again with them.
  import { SvTree } from "@svgrid/grid";
  import { untrack } from "svelte";

  type Props = {
    nodes: TreeNode[];
    selected: string | null;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    /** The ids of the nodes that a click on their label does not close. */
    keepOpen?: ReadonlySet<string>;
    onselect: (id: string) => void;
    ontoggle: (id: string, open: boolean) => void;
  };
  let {
    nodes,
    selected,
    open,
    keepOpen = new Set(),
    onselect,
    ontoggle,
  }: Props = $props();
  let host: HTMLDivElement;
  /** The node of the last select of SvTree: the click on a row selects it before the click
   *  comes to this block. */
  let lastSelect: string | null = null;

  function select(id: string) {
    lastSelect = id;
    onselect(id);
  }

  /** The open nodes that SvTree holds now (not reactive: SvTree owns them). */
  const held = new Set<string>(untrack(() => open));
  /** A new value makes SvTree again. */
  let made = $state(0);

  $effect.pre(() => {
    const want = open;
    if (want.size === held.size && [...want].every((id) => held.has(id)))
      return;
    held.clear();
    for (const id of want) held.add(id);
    untrack(() => (made += 1));
  });

  // the selected row comes into view. SvTree, made again with new open nodes, makes its rows
  // and the panel takes its new height over a few frames: the row is brought into view in each
  // of `ROW_FRAMES` frames (a row that is in view does not move).
  const ROW_FRAMES = 10;
  $effect(() => {
    const id = selected;
    void made;
    if (id === null) return;
    let frame = 0;
    let left = ROW_FRAMES;
    const look = () => {
      host
        ?.querySelector<HTMLElement>('[role="treeitem"][aria-selected="true"]')
        ?.scrollIntoView({ block: "nearest" });
      if ((left -= 1) > 0) frame = requestAnimationFrame(look);
    };
    frame = requestAnimationFrame(look);
    return () => cancelAnimationFrame(frame);
  });

  function toggled(id: string, isOpen: boolean) {
    if (isOpen) held.add(id);
    else held.delete(id);
    ontoggle(id, isOpen);
  }

  function openOnClick(event: MouseEvent) {
    const row = (event.target as Element).closest<HTMLElement>(
      '[role="treeitem"]',
    );
    const expanded = row?.getAttribute("aria-expanded");
    // not a row, or a row with no children
    if (!row || expanded === null || expanded === undefined) return;
    if (expanded === "true" && lastSelect !== null && keepOpen.has(lastSelect))
      return;
    const key = expanded === "true" ? "ArrowLeft" : "ArrowRight";
    row.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  }
</script>

<!-- The keys of the tree are in SvTree (arrows, Enter); this only adds the click. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="tree" onclick={openOnClick} bind:this={host}>
  {#key made}
    <SvTree
      {nodes}
      {selected}
      expandedIds={[...held]}
      onSelect={select}
      onToggle={toggled}
      ariaLabel="tree"
    />
  {/key}
</div>

<style>
  .tree :global(.sv-tree) {
    width: auto;
    border: 0;
    padding: 0;
    font-size: var(--font-size);
  }
  /* the tree is not virtual: the rows are in the normal flow, and a long label wraps */
  .tree :global(.sv-tree__row) {
    height: auto !important;
    min-height: 30px;
    align-items: flex-start;
    padding-top: 4px;
    padding-bottom: 4px;
    box-sizing: border-box;
  }
  .tree :global(.sv-tree__label) {
    white-space: normal;
    overflow-wrap: anywhere;
    text-overflow: clip;
  }
</style>
