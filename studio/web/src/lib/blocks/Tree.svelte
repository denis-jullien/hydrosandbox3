<script lang="ts" module>
  export type TreeNode = { id: string; label: string; children?: TreeNode[] };
</script>

<script lang="ts">
  // A tree on SvTree of @svgrid/grid. SvTree selects on a click of a label and opens a node
  // only with its arrow or a key. Here a click on the label of a node with children also
  // opens or closes it: this block sends the WAI-ARIA key of the tree (right: open, left: close)
  // to the row that the click selected.
  import { SvTree } from "@svgrid/grid";

  type Props = {
    nodes: TreeNode[];
    selected: string | null;
    onselect: (id: string) => void;
  };
  let { nodes, selected, onselect }: Props = $props();

  function openOnClick(event: MouseEvent) {
    const row = (event.target as Element).closest<HTMLElement>(
      '[role="treeitem"]',
    );
    const open = row?.getAttribute("aria-expanded");
    if (!row || open === null || open === undefined) return; // not a row, or a row with no children
    const key = open === "true" ? "ArrowLeft" : "ArrowRight";
    row.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  }
</script>

<!-- The keys of the tree are in SvTree (arrows, Enter); this only adds the click. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div class="tree" onclick={openOnClick}>
  <SvTree {nodes} {selected} onSelect={onselect} ariaLabel="tree" />
</div>

<style>
  .tree :global(.sv-tree) {
    width: auto;
    border: 0;
    padding: 0;
    font-size: var(--font-size);
  }
</style>
