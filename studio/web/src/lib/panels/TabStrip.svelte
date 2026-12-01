<script lang="ts">
  // The tabs of the page in the header (design 6.1 of the piece tabs), at the place of the name
  // of the craft. The first tab is the craft: it has the name of the craft and no close button.
  // Each other tab has the `use` name of its piece and a close button (its name for a screen
  // reader: `Close the tab <use>`). The roles and the keys are those of the WAI-ARIA tabs: a
  // `tablist` with one `tab` in the tab order (the active one, `aria-selected`); the arrow
  // keys, Home and End move to a tab and choose it; Delete closes a piece tab. The active tab
  // has the accent text and a bar at its foot: not a colour only. The close button of the
  // active tab is in the tab order. The tablist owns its tabs only: it has `display: contents`,
  // so that its tabs and the close buttons (after it in the document) are items of one row,
  // each close button after its tab (CSS `order`). Each tab controls the work area of the page
  // (`aria-controls`, the id `WORK_AREA`). After a close (the close button, or Delete), the
  // focus goes to the tab that is now active. The strip scrolls when it is wider than its room, and the
  // active tab comes into view. The button `+` at the end (its name: `Open a piece in a tab`)
  // lists each piece of the craft in the order of `use`; a choice opens its tab or goes to it.
  // With no piece there is no `+`. (The look is for a later task.)
  import { tick } from "svelte";
  import Icon from "#lib/blocks/Icon.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import { tabDomId, WORK_AREA } from "./tabs.ts";

  /** A tab: its id, its label, and true when it can close (a piece tab). */
  type Tab = { id: string; label: string; closable: boolean };
  type Props = {
    tabs: readonly Tab[];
    /** The id of the active tab. */
    active: string;
    /** The `use` names of the pieces of the craft, in the order of `use`. */
    pieces: readonly string[];
    ongo: (id: string) => void;
    onclose: (id: string) => void;
    /** Open the tab of the piece `use`, or go to it. */
    onopen: (use: string) => void;
    /** True while the list of the `+` is open. */
    listOpen?: boolean;
  };
  let {
    tabs,
    active,
    pieces,
    ongo,
    onclose,
    onopen,
    listOpen = $bindable(false),
  }: Props = $props();

  let strip: HTMLDivElement;
  const uid = $props.id();

  // The active tab comes into view. Only the strip moves, not the page around it.
  $effect(() => {
    void active;
    void tabs.length;
    const tab = strip.querySelector<HTMLElement>('[aria-selected="true"]');
    if (tab === null) return;
    const at = tab.getBoundingClientRect();
    const view = strip.getBoundingClientRect();
    if (at.left < view.left) strip.scrollLeft -= view.left - at.left;
    else if (at.right > view.right) strip.scrollLeft += at.right - view.right;
  });

  /** Choose the tab `k` (an arrow key) and move the focus to it. */
  function choose(k: number) {
    const tab = tabs[(k + tabs.length) % tabs.length];
    ongo(tab.id);
    strip
      .querySelector<HTMLElement>(`[data-tab="${CSS.escape(tab.id)}"]`)
      ?.focus();
  }

  function keys(event: KeyboardEvent, k: number) {
    const tab = tabs[k];
    if (event.key === "ArrowRight") choose(k + 1);
    else if (event.key === "ArrowLeft") choose(k - 1);
    else if (event.key === "Home") choose(0);
    else if (event.key === "End") choose(tabs.length - 1);
    else if (event.key === "Delete" && tab.closable) void close(tab.id);
    else return;
    event.preventDefault();
  }

  /** Close the tab `id`; the focus goes to the tab that is now active. */
  async function close(id: string) {
    onclose(id);
    await tick();
    strip.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
  }

  function pick(use: string) {
    listOpen = false;
    onopen(use);
  }
</script>

<div class="tab-strip">
  <div class="tab-room" bind:this={strip}>
    <div class="tab-row">
      <div class="tab-list" role="tablist" aria-label="Tabs of the page">
        {#each tabs as tab, k (tab.id)}
          {@const chosen = tab.id === active}
          <button
            type="button"
            role="tab"
            class="tab-name"
            class:tab-chosen={chosen}
            style:order={2 * k}
            id={tabDomId(tab.id)}
            data-tab={tab.id}
            aria-selected={chosen}
            aria-controls={WORK_AREA}
            aria-keyshortcuts={tab.closable ? "Delete" : undefined}
            tabindex={chosen ? 0 : -1}
            title={tab.closable ? `The piece ${tab.label}` : tab.label}
            onclick={() => ongo(tab.id)}
            onkeydown={(event) => keys(event, k)}
          >
            {tab.label}
          </button>
        {/each}
      </div>
      {#each tabs as tab, k (tab.id)}
        {#if tab.closable}
          <button
            type="button"
            class="tab-close"
            class:tab-chosen={tab.id === active}
            style:order={2 * k + 1}
            aria-label={`Close the tab ${tab.label}`}
            title={`Close the tab ${tab.label}`}
            tabindex={tab.id === active ? 0 : -1}
            onclick={() => close(tab.id)}
          >
            <Icon name="close" />
          </button>
        {/if}
      {/each}
    </div>
  </div>
  {#if pieces.length > 0}
    <div class="tab-plus">
      <Popover bind:open={listOpen} label="Open a piece in a tab">
        {#snippet trigger()}
          <Icon name="plus" />
        {/snippet}
        <div class="piece-list" data-panel="open-piece">
          <p class="piece-title" id={`${uid}-pieces`}>Open a piece in a tab</p>
          <ul aria-labelledby={`${uid}-pieces`}>
            {#each pieces as use (use)}
              <li>
                <button
                  type="button"
                  class="piece-row"
                  onclick={() => pick(use)}
                >
                  {use}
                </button>
              </li>
            {/each}
          </ul>
        </div>
      </Popover>
    </div>
  {/if}
</div>

<style>
  .tab-strip {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
  }
  /* the tabs scroll in their room; no tab is cut */
  .tab-room {
    min-width: 0;
    overflow-x: auto;
    scrollbar-width: none;
  }
  /* one row: the tabs and their close buttons (the tablist gives its tabs to the row) */
  .tab-row {
    display: flex;
    align-items: stretch;
  }
  .tab-list {
    display: contents;
  }
  .tab-name,
  .tab-close {
    flex: none;
    box-sizing: border-box;
    height: 34px;
    border-bottom: 2px solid transparent;
  }
  /* the active tab: the accent text, a heavier weight and a bar at its foot */
  .tab-name.tab-chosen,
  .tab-close.tab-chosen {
    border-bottom-color: var(--accent);
  }
  .tab-name:not(:first-child) {
    margin-left: 2px;
  }
  .tab-name {
    padding: 0 8px;
    border-radius: var(--control-radius) var(--control-radius) 0 0;
    color: var(--panel-muted);
    font-size: var(--font-size);
    white-space: nowrap;
    cursor: pointer;
  }
  .tab-name.tab-chosen {
    color: var(--accent);
    font-weight: 600;
  }
  .tab-name:hover,
  .tab-close:hover {
    background: var(--hover-background);
  }
  .tab-name:focus-visible,
  .tab-close:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .tab-close {
    --icon-size: 14px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    margin-right: 2px;
    padding: 0;
    border-radius: var(--control-radius) var(--control-radius) 0 0;
    color: var(--panel-muted);
    cursor: pointer;
  }
  .tab-plus {
    flex: none;
  }
  .piece-title {
    margin: 0 0 4px;
    color: var(--panel-muted);
    font-size: var(--font-size);
    font-weight: 600;
  }
  .piece-list ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .piece-row {
    display: block;
    box-sizing: border-box;
    width: 100%;
    min-height: var(--row-height);
    padding: 0 6px;
    border-radius: var(--control-radius);
    text-align: start;
    font-size: var(--font-size);
    cursor: pointer;
  }
  .piece-row:hover {
    background: var(--hover-background);
  }
  .piece-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
</style>
