<script lang="ts">
  // Quick find (design 9 of the page redesign): a button in the header, and the list of the
  // block Command that it opens (the key Ctrl K opens it too). The list holds the rows of the
  // tree of the active tab, the tools of the ribbon of now, `Open <use> in a tab` for each
  // piece, then the rows of the other open tabs (each says its tab), whose label holds the typed
  // words (find.ts). Enter runs the chosen hit: a row is selected as a click on it in the tree
  // (a row of another tab: the page goes to that tab first), a tool runs, a tab opens. Escape
  // closes the list and changes nothing.
  import Command from "#lib/blocks/Command.svelte";
  import Icon from "#lib/blocks/Icon.svelte";
  import { keyOf } from "#lib/keys.ts";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import { hitsOf, type TabTree } from "./find.ts";
  import type { ToolSpec } from "./ribbon.ts";

  type Props = {
    /** True while the list is open. The page owns it: its key opens it. */
    open?: boolean;
    /** The tree of the active tab. */
    tree: TreeNode[] | null;
    /** The trees of the other open tabs, in the order of the tabs. */
    others: readonly TabTree[];
    /** The tools of the ribbon of now. */
    tools: ToolSpec[];
    /** Select the row `id` of the tab `tab` (null: the active tab), as a click on it in the
     *  tree. */
    onrow: (id: string, tab: string | null) => void;
    /** Run the tool `id`. */
    ontool: (id: string) => void;
    /** The `use` names of the pieces of the craft: each has a hit that opens its tab. */
    pieces: readonly string[];
    /** Open the tab of the piece `use` (or go to it). */
    onopen: (use: string) => void;
  };
  let {
    open = $bindable(false),
    tree,
    others,
    tools,
    onrow,
    ontool,
    pieces,
    onopen,
  }: Props = $props();

  const key = keyOf("quick_find");
  let query = $state("");

  const hits = $derived(hitsOf(tree ?? [], tools, query, pieces, others));
  /** The id of an item is the place of its hit in the list: two hits can have the same id
   *  (a row and a tool, a row of two tabs). */
  const items = $derived(
    hits.map((hit, k) => ({ id: String(k), label: hit.label, hint: hit.hint })),
  );

  function run(item: string) {
    const hit = hits[Number(item)];
    if (hit === undefined) return;
    if (hit.run === "tool") ontool(hit.id);
    else if (hit.run === "open") onopen(hit.id);
    else onrow(hit.id, hit.tab?.id ?? null);
  }
</script>

<button
  type="button"
  class="find-button"
  aria-label="Quick find"
  title={key === null ? "Quick find" : `Quick find (${key})`}
  onclick={() => (open = true)}
>
  <Icon name="find" />
  <span class="find-words">Quick find</span>
  {#if key !== null}<kbd class="find-key">{key}</kbd>{/if}
</button>
<Command
  bind:open
  bind:query
  found
  {items}
  onrun={run}
  placeholder="Find a row of the tree or a tool by its name"
/>

<style>
  /* as a search field of the header: a thin border, the icon, the words, the key */
  .find-button {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 8px;
    box-sizing: border-box;
    height: 28px;
    padding: 0 6px 0 8px;
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    background: var(--panel-background);
    color: var(--panel-muted);
    font-size: var(--font-size);
    line-height: var(--line-height);
    cursor: pointer;
  }
  .find-button:hover {
    border-color: var(--control-border);
    color: var(--panel-text);
  }
  .find-button:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }
  .find-words {
    min-width: 80px;
    text-align: left;
    color: var(--panel-text);
  }
  /* a narrow window: the icon only, so that the crumb keeps the selected name whole (the
     button keeps its name for a screen reader, and its hover text has the key) */
  @media (max-width: 1279px) {
    .find-words,
    .find-key {
      display: none;
    }
  }
  .find-key {
    padding: 0 5px;
    border: 1px solid var(--panel-border);
    border-radius: 3px;
    background: var(--hover-background);
    color: var(--panel-muted);
    font-family: var(--font);
    font-size: var(--font-size);
    line-height: 18px;
  }
</style>
