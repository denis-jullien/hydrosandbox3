<script lang="ts">
  // A floating panel on SvCollapsible of @svgrid/grid: a title, and a click on it makes the
  // panel small (its title only) or full again. A drag edge of our own at the right side (or
  // at the left side, for a panel at the right of the window) makes it wider or narrower,
  // between a least and a largest width; the arrow keys move the edge too. (SvSplitter
  // divides a box into two panes; a floating panel has no second pane.)
  // The panel has `data-covers`: the page reads its rectangle for the free area of the view.
  import { SvCollapsible } from "@svgrid/grid";
  import type { Snippet } from "svelte";

  type Props = {
    title: string;
    /** The name of the panel for the tests and the page (`data-panel`). */
    name: string;
    small?: boolean;
    width?: number;
    minWidth?: number;
    maxWidth?: number;
    /** The largest height of the body (a CSS length); the body scrolls. */
    maxHeight?: string;
    /** The side of the drag edge. */
    edge?: "left" | "right";
    children?: Snippet;
  };
  let {
    title,
    name,
    small = $bindable(false),
    width = $bindable(300),
    minWidth = 200,
    maxWidth = 640,
    maxHeight,
    edge = "right",
    children,
  }: Props = $props();

  /** The step of an arrow key, CSS pixels. */
  const STEP = 16;
  const clamp = (w: number) =>
    Math.round(Math.min(maxWidth, Math.max(minWidth, w)));

  let drag: { x: number; width: number } | null = null;

  function down(event: PointerEvent) {
    drag = { x: event.clientX, width };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }
  /** +1 when a move of the edge to the right makes the panel wider. */
  const sense = $derived(edge === "right" ? 1 : -1);

  function move(event: PointerEvent) {
    if (drag) width = clamp(drag.width + sense * (event.clientX - drag.x));
  }
  function up() {
    drag = null;
  }
  function key(event: KeyboardEvent) {
    if (event.key === "ArrowLeft") width = clamp(width - sense * STEP);
    else if (event.key === "ArrowRight") width = clamp(width + sense * STEP);
    else return;
    event.preventDefault();
  }
</script>

<section class="panel" data-covers data-panel={name} style:width={`${width}px`}>
  <SvCollapsible {title} bind:open={() => !small, (open) => (small = !open)}>
    <div class="body" style:max-height={maxHeight}>
      {@render children?.()}
    </div>
  </SvCollapsible>
  <!-- A focusable separator is a widget (WAI-ARIA window splitter): the arrow keys move it. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class="edge"
    class:left={edge === "left"}
    role="separator"
    aria-orientation="vertical"
    aria-label={`Width of the panel ${title}`}
    aria-valuenow={width}
    aria-valuemin={minWidth}
    aria-valuemax={maxWidth}
    tabindex="0"
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onkeydown={key}
  ></div>
</section>

<style>
  .panel {
    position: relative;
    box-sizing: border-box;
    background: var(--panel-background);
    color: var(--panel-text);
    border-radius: 10px;
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size);
    pointer-events: auto;
  }
  .panel :global(.sv-collapse__trigger) {
    font-size: var(--font-size);
    padding: 8px 12px;
  }
  .panel :global(.sv-collapse__content) {
    padding: 0 12px;
  }
  .body {
    overflow: auto;
  }
  .edge {
    position: absolute;
    top: 8px;
    bottom: 8px;
    right: -5px;
    width: 10px;
    cursor: ew-resize;
    touch-action: none;
  }
  .edge.left {
    right: auto;
    left: -5px;
  }
  .edge:hover,
  .edge:focus-visible {
    outline: none;
    background: linear-gradient(
      to right,
      transparent 4px,
      var(--accent) 4px,
      var(--accent) 6px,
      transparent 6px
    );
  }
</style>
