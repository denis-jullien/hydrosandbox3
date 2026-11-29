<script lang="ts" module>
  export type TreeNode = { id: string; label: string; children?: TreeNode[] };
</script>

<script lang="ts">
  // A tree on SvTree of @svgrid/grid. SvTree selects on a click of a label and opens a node
  // only with its arrow or a key. Here a click on the label of a node with children also
  // opens or closes it: this block sends the WAI-ARIA key of the tree (right: open, left: close)
  // to the row that the click selected.
  //
  // The open nodes. SvTree reads its open nodes one time and then keeps them itself; it tells
  // each change with `onToggle`. This block keeps a copy of them. When the page gives open
  // nodes that differ from that copy (a new error opens a step, the filter opens all), the
  // block makes SvTree again with them.
  import { SvTree } from "@svgrid/grid";
  import { untrack } from "svelte";

  type Props = {
    nodes: TreeNode[];
    selected: string | null;
    /** The ids of the open nodes. */
    open: ReadonlySet<string>;
    onselect: (id: string) => void;
    ontoggle: (id: string, open: boolean) => void;
  };
  let { nodes, selected, open, onselect, ontoggle }: Props = $props();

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
    if (!row || expanded === null || expanded === undefined) return; // not a row, or a row with no children
    const key = expanded === "true" ? "ArrowLeft" : "ArrowRight";
    row.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  }
</script>

<!-- The keys of the tree are in SvTree (arrows, Enter); this only adds the click. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="tree" onclick={openOnClick}>
  {#key made}
    <SvTree
      {nodes}
      {selected}
      expandedIds={[...held]}
      onSelect={onselect}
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
</style>
