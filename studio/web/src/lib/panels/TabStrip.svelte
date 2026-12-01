<script lang="ts">
  // The tabs of the page in the header (design 6.1 of the piece tabs), at the place of the name
  // of the craft. The first tab is the craft: it has the name of the craft and no close button.
  // Each other tab has the sign of a piece (the icon of a piece row of the tree), the `use` name
  // of its piece and a close button (its name for a screen reader: `Close the tab <use>`). The
  // roles and the keys are those of the WAI-ARIA tabs: a `tablist` with one `tab` in the tab
  // order (the active one, `aria-selected`); the arrow keys, Home and End move to a tab and
  // choose it; Delete closes a piece tab. The close button of the active tab is in the tab
  // order. The tablist owns its tabs only: it has `display: contents`, so that its tabs and the
  // close buttons (after it in the document) are items of one row, each close button after its
  // tab (CSS `order`). Each tab controls the work area of the page (`aria-controls`, the id
  // `WORK_AREA`). After a close (the close button, or Delete), the focus goes to the tab that
  // is now active. The button `+` at the end (its name: `Open a piece in a tab`) lists each
  // piece of the craft in the order of `use`; a choice opens its tab or goes to it. With no
  // piece there is no `+`.
  //
  // The look. The active tab is a box that is open at its foot: it has the ground of the
  // ribbon and no rule under it, so it reads as one area with the ribbon. It has a bar in the
  // accent colour at its top, a heavier label in the colour of the text, and its close button
  // always shows: not a colour only. A label has the room of its heavy form in each state, so a
  // change of tab moves no other tab. A long label takes the ellipsis at `--tab-label-max`
  // (the hover text has the whole name). The close button of a tab that is not active is
  // quiet (a light sign); a tab and its close button have one ground under the pointer.
  //
  // The strip scrolls when it is wider than its room (it has no scroll bar). The craft tab
  // stays at the left; a fade at a cut edge says that tabs are hidden there; the active tab
  // comes into the part that shows. The list of the `+` goes to each piece tab.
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

  /** The widths of the fades at the left and at the right cut edge of the strip, px (the style
   *  has the same values). */
  const FADE = 24;
  const FADE_END = 32;
  /** True when tabs are hidden at the left (under the craft tab) or at the right. */
  let moreStart = $state(false);
  let moreEnd = $state(false);
  /** The id of the tab under the pointer (the tab or its close button), or null. */
  let hot = $state<string | null>(null);

  /** Bring the active tab, with its close button, into the part of the strip that shows:
   *  right of the craft tab (it stays at the left) and clear of the fades. Only the strip
   *  moves, not the page around it. Then find the cut edges. */
  function reveal() {
    const tab = strip.querySelector<HTMLElement>('[aria-selected="true"]');
    const first = strip.querySelector<HTMLElement>('[role="tab"]');
    if (tab !== null && first !== null && tab !== first) {
      const close = strip.querySelector<HTMLElement>(".tab-close.tab-chosen");
      const view = strip.getBoundingClientRect();
      const left = tab.getBoundingClientRect().left;
      const right = (close ?? tab).getBoundingClientRect().right;
      const from = view.left + first.getBoundingClientRect().width + FADE;
      const to = view.right - FADE_END;
      if (left < from) strip.scrollLeft -= from - left;
      else if (right > to) strip.scrollLeft += right - to;
    }
    edges();
  }

  /** Find the edges of the strip where tabs are hidden. */
  function edges() {
    moreStart = strip.scrollLeft > 0.5;
    moreEnd = strip.scrollLeft + strip.clientWidth < strip.scrollWidth - 0.5;
  }

  // a change of the tabs or of the active tab, and a change of the room of the strip
  $effect(() => {
    void active;
    void tabs.map((tab) => tab.label).join();
    reveal();
  });
  $effect(() => {
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(reveal);
    watch.observe(strip);
    return () => watch.disconnect();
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
  <div class="tab-window" class:more-start={moreStart} class:more-end={moreEnd}>
    <div class="tab-room" bind:this={strip} onscroll={edges}>
      <div class="tab-list" role="tablist" aria-label="Tabs of the page">
        {#each tabs as tab, k (tab.id)}
          {@const chosen = tab.id === active}
          <button
            type="button"
            role="tab"
            class="tab-name"
            class:tab-chosen={chosen}
            class:tab-piece={tab.closable}
            class:tab-hot={tab.id === hot}
            style:order={2 * k}
            id={tabDomId(tab.id)}
            data-tab={tab.id}
            aria-selected={chosen}
            aria-controls={WORK_AREA}
            aria-keyshortcuts={tab.closable ? "Delete" : undefined}
            tabindex={chosen ? 0 : -1}
            title={tab.closable
              ? `The piece ${tab.label}`
              : `The craft ${tab.label}`}
            onclick={() => ongo(tab.id)}
            onkeydown={(event) => keys(event, k)}
            onpointerenter={() => (hot = tab.id)}
            onpointerleave={() => (hot = null)}
          >
            {#if tab.closable}
              <span class="tab-kind"><Icon name="piece" /></span>
            {/if}
            <span class="tab-label" data-label={tab.label}>
              <span class="tab-words">{tab.label}</span>
            </span>
          </button>
        {/each}
      </div>
      {#each tabs as tab, k (tab.id)}
        {#if tab.closable}
          <button
            type="button"
            class="tab-close"
            class:tab-chosen={tab.id === active}
            class:tab-hot={tab.id === hot}
            style:order={2 * k + 1}
            aria-label={`Close the tab ${tab.label}`}
            title={`Close the tab ${tab.label}`}
            tabindex={tab.id === active ? 0 : -1}
            onclick={() => close(tab.id)}
            onpointerenter={() => (hot = tab.id)}
            onpointerleave={() => (hot = null)}
          >
            <span class="close-box"><Icon name="close" /></span>
          </button>
        {/if}
      {/each}
    </div>
  </div>
  {#if pieces.length > 0}
    <div class="tab-plus">
      <Popover bind:open={listOpen} label="Open a piece in a tab" quiet>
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
                  <span class="piece-sign"><Icon name="piece" /></span>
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
    /* the largest width of a label: about 24 letters of the text size (6.6 px a letter) */
    --tab-label-max: 160px;
    /* a tab: from 4 px under the top of the header to the foot of its rule */
    --tab-height: 36px;
    /* the room under a label, so that its line is the line of the crumb */
    --tab-foot: 6px;
    display: flex;
    align-items: flex-end;
    gap: 2px;
    min-width: 0;
  }
  /* the part of the strip that shows; the fades are at its cut edges */
  .tab-window {
    position: relative;
    display: flex;
    flex: 0 1 auto;
    min-width: 0;
  }
  /* The tabs scroll in their room; no tab is cut. One row: the tabs and their close buttons
     (the tablist gives its tabs to the row). */
  .tab-room {
    display: flex;
    align-items: flex-end;
    min-width: 0;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
  }
  .tab-list {
    display: contents;
  }
  /* A tab and its close button are one box. The rule of the header is their foot. */
  .tab-name,
  .tab-close {
    display: inline-flex;
    flex: none;
    align-items: center;
    box-sizing: border-box;
    height: var(--tab-height);
    padding: 0 7px var(--tab-foot);
    border: 1px solid transparent;
    border-top-width: 2px;
    border-bottom-color: var(--panel-border);
    color: var(--panel-muted);
    font-size: var(--font-size);
    white-space: nowrap;
    cursor: pointer;
  }
  .tab-name {
    gap: 5px;
    border-radius: var(--control-radius) var(--control-radius) 0 0;
  }
  .tab-name:not(:first-child) {
    margin-left: 2px;
  }
  /* the label and the sign of the close button: 8 px apart, as the label and the left edge */
  .tab-name.tab-piece {
    padding-right: 4px;
    border-right-width: 0;
    border-top-right-radius: 0;
  }
  .tab-close {
    justify-content: center;
    width: 24px;
    padding: 0 2px var(--tab-foot) 1px;
    border-left-width: 0;
    border-radius: 0 var(--control-radius) 0 0;
  }
  /* the craft tab stays at the left of the strip: the piece tabs go under it */
  .tab-name:first-child {
    position: sticky;
    left: 0;
    z-index: 1;
    background: var(--panel-background);
  }
  /* a tab and its close button under the pointer: one ground */
  .tab-hot {
    background: var(--hover-background);
  }
  .tab-name.tab-hot {
    color: var(--panel-text);
  }
  /* The active tab: the ground of the ribbon and no rule at its foot, a bar at its top, a
     heavier label. */
  .tab-name.tab-chosen,
  .tab-close.tab-chosen {
    border-color: var(--accent) var(--panel-border) var(--panel-background);
    background: var(--panel-background);
    color: var(--panel-text);
  }
  .tab-name.tab-chosen {
    font-weight: 600;
  }
  .tab-name:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -3px;
  }
  .tab-kind {
    display: inline-flex;
  }
  /* The label and, out of sight, its heavy form in the same cell: the tab has one width in
     the two states. */
  .tab-label {
    display: grid;
    min-width: 0;
    max-width: var(--tab-label-max);
  }
  .tab-words,
  .tab-label::after {
    grid-area: 1 / 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tab-label::after {
    content: attr(data-label);
    font-weight: 600;
    visibility: hidden;
  }
  /* The close button: its sign in a small box, which has a ground under the pointer and the
     focus ring. The button is 24 px by the height of the tab. On a tab that is not active the
     sign is light (3.5:1 on the header). */
  .tab-close:not(.tab-chosen) {
    color: var(--control-border);
  }
  .tab-close.tab-hot {
    color: var(--panel-muted);
  }
  .close-box {
    --icon-size: 14px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border-radius: var(--control-radius);
  }
  .tab-close:hover .close-box {
    background: var(--panel-border);
    color: var(--panel-text);
  }
  .tab-close.tab-chosen:hover .close-box {
    background: var(--hover-background);
  }
  .tab-close:focus-visible {
    outline: none;
  }
  /* the ring is inside the box: it does not touch the edge of the tab */
  .tab-close:focus-visible .close-box {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  /* A fade at a cut edge: tabs are hidden there. At the left it starts at the craft tab. It is
     as wide as a close button and solid for its first 8 px: a cut close button does not show
     beside the craft tab (that tab has no close button). A shadow at the cut edge is the sign
     that does not depend on what is under the fade (a hidden tab can be wholly under it). */
  .tab-name:first-child::after,
  .tab-window::after {
    content: "";
    position: absolute;
    top: 0;
    bottom: 1px;
    width: 24px;
    pointer-events: none;
    opacity: 0;
  }
  .tab-name:first-child::after {
    left: calc(100% + 1px);
    bottom: 0;
    background: linear-gradient(
      to right,
      var(--panel-background) 8px,
      transparent
    );
    box-shadow: inset 6px 0 6px -4px var(--edge-shadow);
  }
  /* at the right it is longer: it covers the sign of a cut tab too, so that no sign stands
     alone beside the `+` */
  .tab-window::after {
    right: 0;
    width: 32px;
    background: linear-gradient(
      to left,
      var(--panel-background) 8px,
      transparent
    );
    box-shadow: inset -6px 0 6px -4px var(--edge-shadow);
  }
  .more-start .tab-name:first-child::after,
  .more-end.tab-window::after {
    opacity: 1;
  }
  /* with tabs under it, the craft tab has a rule at its right: the edge of the part that
     scrolls */
  .more-start .tab-name:first-child:not(.tab-chosen) {
    border-right-color: var(--panel-border);
    border-top-right-radius: 0;
  }
  /* the `+`: a quiet square on the line of the labels */
  .tab-plus {
    display: flex;
    flex: none;
    margin-bottom: 8px;
    color: var(--panel-muted);
  }
  .piece-title {
    margin: 0 0 4px;
    padding: 0 6px;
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
    display: flex;
    align-items: center;
    gap: 8px;
    box-sizing: border-box;
    width: 100%;
    min-height: var(--row-height);
    padding: 0 6px;
    border-radius: var(--control-radius);
    text-align: start;
    font-size: var(--font-size);
    cursor: pointer;
  }
  .piece-sign {
    display: inline-flex;
    color: var(--panel-muted);
  }
  .piece-row:hover {
    background: var(--hover-background);
  }
  .piece-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
</style>
