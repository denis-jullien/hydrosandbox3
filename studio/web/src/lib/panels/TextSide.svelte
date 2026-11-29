<script lang="ts">
  // The right side of the window: the text panel, under the row of the bar of the view (the
  // bar is about 630 px wide and can reach over the right side) and above the axes marker and
  // the line of the back end in the lower right corner. In a narrow window the text panel is
  // shown narrower (not below its least width) to keep some view between it and the panels at
  // the left; the width that the person chose comes back when the window is wide again.
  import type { Session } from "#lib/link/session.svelte.ts";
  import type { Selection } from "#lib/state/selection.svelte.ts";
  import type { TextFocus } from "#lib/state/text.svelte.ts";
  import { MARKER_SPACE } from "#lib/view/axes.ts";
  import TextPanel from "./TextPanel.svelte";

  type Props = {
    session: Session;
    selection: Selection;
    focus: TextFocus;
    /** The right edge of the panels at the left and the gap after them, CSS pixels. */
    freeLeft: number;
    /** The width of the text panel as it is drawn and its gaps, CSS pixels (a small panel
     *  keeps its width: its title row is as wide). */
    freeRight?: number;
  };
  let {
    session,
    selection,
    focus,
    freeLeft,
    freeRight = $bindable(0),
  }: Props = $props();

  const GAP = 8;
  /** The height of a card around the editor and its head: the title row, the borders and the
   *  space above and below the body (blocks/Card.svelte), CSS pixels. */
  const TITLE = 60;
  /** The least width of the text panel, CSS pixels. */
  const LEAST = 280;
  /** The least width of view between the text panel and the panels at the left. */
  const VIEW_LEAST = 160;

  /** The width that the person chose (the drag edge). */
  let chosen = $state(420);
  let innerWidth = $state(1600);
  /** The height of the right side: from under the bar of the view to a gap above the marker. */
  let height = $state(600);
  /** The width of the right side as it is drawn (0 when the panels are hidden). */
  let drawn = $state(0);

  const largest = $derived(
    Math.max(LEAST, innerWidth - freeLeft - GAP - VIEW_LEAST),
  );
  const width = $derived(Math.min(chosen, largest));
  $effect(() => {
    freeRight = drawn > 0 ? 2 * GAP + drawn : 0;
  });
</script>

<svelte:window bind:innerWidth />

<div
  class="right"
  style:bottom={`${MARKER_SPACE + GAP}px`}
  bind:clientHeight={height}
  bind:offsetWidth={drawn}
>
  <TextPanel
    {session}
    {selection}
    {focus}
    height={Math.max(160, height - TITLE)}
    minWidth={LEAST}
    bind:width={() => width, (w) => (chosen = w)}
  />
</div>

<style>
  .right {
    position: fixed;
    top: calc(2 * var(--gap) + var(--view-bar-height));
    right: var(--gap);
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    pointer-events: none;
  }
</style>
