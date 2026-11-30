<script lang="ts">
  // A floating card over the view (design 6 of the page redesign): a title row, a body that
  // scrolls and a foot. A click on the title makes the card small (its title only) or full
  // again. A close button shows when `onclose` is given. When `width` is a number, a drag edge
  // at the right side (or at the left side, for a card at the right of the window) makes the
  // card wider or narrower between a least and a largest width; the arrow keys move the edge
  // too. The card is not higher than the box around it: the body scrolls. With `fill` the card
  // is as high as the box around it, and its body is a column: a child of the body with
  // `flex: 1` takes the room that is left (the editor of the text card).
  // The card has `data-card`: the page reads its rectangle for the free area of the view.
  // The body stays in the page when the card is small: the content keeps its state (an
  // editor, a scroll position).
  import type { Snippet } from "svelte";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import XIcon from "@lucide/svelte/icons/x";

  type Props = {
    title: string;
    small?: boolean;
    /** The width in CSS pixels, with a drag edge. Null: the width of the box around it. */
    width?: number | null;
    /** The close button calls it. Null: no close button. */
    onclose?: (() => void) | null;
    /** A small word at the right of the title (the kind of the thing). It is not cut: a
     *  long title takes the ellipsis. */
    kind?: string | null;
    /** A line of words at the right of the title (the state of what the card holds). The
     *  title is not cut: a long line takes the ellipsis, and its hover text is the line. */
    line?: string | null;
    minWidth?: number;
    maxWidth?: number;
    /** The side of the drag edge. */
    edge?: "left" | "right";
    /** True: the card takes the whole height of the box around it (not when it is small). */
    fill?: boolean;
    children?: Snippet;
    foot?: Snippet;
  };
  let {
    title,
    small = $bindable(false),
    width = $bindable<number | null>(null),
    onclose = null,
    kind = null,
    line = null,
    minWidth = 200,
    maxWidth = 640,
    edge = "right",
    fill = false,
    children,
    foot,
  }: Props = $props();

  /** The step of an arrow key, CSS pixels. */
  const STEP = 16;
  const clamp = (w: number) =>
    Math.round(Math.min(maxWidth, Math.max(minWidth, w)));

  let drag: { x: number; width: number } | null = null;
  /** +1 when a move of the edge to the right makes the card wider. */
  const sense = $derived(edge === "right" ? 1 : -1);

  function down(event: PointerEvent) {
    if (width === null) return;
    drag = { x: event.clientX, width };
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }
  function move(event: PointerEvent) {
    if (drag) width = clamp(drag.width + sense * (event.clientX - drag.x));
  }
  function up() {
    drag = null;
  }
  function key(event: KeyboardEvent) {
    if (width === null) return;
    if (event.key === "ArrowLeft") width = clamp(width - sense * STEP);
    else if (event.key === "ArrowRight") width = clamp(width + sense * STEP);
    else return;
    event.preventDefault();
  }
</script>

<section
  class="card"
  class:small
  class:lined={line !== null}
  class:fills={fill}
  data-card
  style:width={width === null ? undefined : `${width}px`}
>
  <header>
    <h2>
      <button
        type="button"
        class="title"
        data-card-title
        aria-expanded={!small}
        title={small ? "Show the card" : "Make the card small"}
        onclick={() => (small = !small)}
      >
        <span class="chevron" aria-hidden="true"><ChevronDownIcon /></span>
        <span class="name" {title}>{title}</span>
      </button>
    </h2>
    {#if kind !== null}<span class="kind">{kind}</span>{/if}
    {#if line !== null}
      <span class="card-line" data-card-line title={line}>{line}</span>
    {/if}
    {#if onclose !== null}
      <button
        type="button"
        class="close"
        aria-label={`Close ${title}`}
        title="Close"
        onclick={() => onclose()}
      >
        <XIcon />
      </button>
    {/if}
  </header>
  <div class="body" hidden={small}>
    {@render children?.()}
  </div>
  {#if foot && !small}
    <footer>{@render foot()}</footer>
  {/if}
  {#if width !== null}
    <!-- A focusable separator is a widget (WAI-ARIA window splitter): the arrow keys move it. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
    <div
      class="edge"
      class:left={edge === "left"}
      role="separator"
      aria-orientation="vertical"
      aria-label={`Width of the card ${title}`}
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
  {/if}
</section>

<style>
  .card {
    /* the space at the sides of the body; a child that goes from edge to edge takes it back */
    --card-pad: 12px;
    position: relative;
    display: flex;
    flex-direction: column;
    box-sizing: border-box;
    min-height: 0;
    max-height: 100%;
    background: var(--panel-background);
    color: var(--panel-text);
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
    box-shadow: var(--card-shadow);
    font-size: var(--font-size);
    line-height: var(--line-height);
    pointer-events: auto;
  }
  header {
    flex: none;
    display: flex;
    align-items: center;
    gap: 6px;
    height: 36px;
    padding: 0 6px 0 4px;
    border-bottom: 1px solid var(--panel-border);
  }
  .small header {
    border-bottom-color: transparent;
  }
  h2 {
    flex: 1 1 auto;
    min-width: 0;
    margin: 0;
    font-size: var(--font-size-title);
    line-height: 22px;
    font-weight: 600;
  }
  .title {
    display: flex;
    align-items: center;
    gap: 4px;
    width: 100%;
    height: var(--row-height);
    padding: 0 4px 0 2px;
    border-radius: var(--control-radius);
    font-weight: 600;
    text-align: start;
    cursor: pointer;
  }
  .title:hover,
  .close:hover {
    background: var(--hover-background);
  }
  .name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .chevron {
    display: inline-flex;
    flex: none;
    color: var(--panel-muted);
    transition: transform 120ms ease-out;
  }
  .small .chevron {
    transform: rotate(-90deg);
  }
  .chevron :global(svg),
  .close :global(svg) {
    width: 16px;
    height: 16px;
  }
  .kind {
    flex: none;
    color: var(--panel-muted);
  }
  /* a card with a line: the title keeps its width, the line takes the room that is left */
  .lined h2 {
    flex: none;
  }
  .card-line {
    flex: 1 1 0;
    min-width: 0;
    padding-right: 6px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    text-align: end;
    color: var(--panel-muted);
  }
  .close {
    flex: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: var(--control-height);
    height: var(--control-height);
    border-radius: var(--control-radius);
    color: var(--panel-muted);
    cursor: pointer;
  }
  .close:hover {
    color: var(--panel-text);
  }
  .title:focus-visible,
  .close:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .body {
    flex: 1 1 auto;
    min-height: 0;
    overflow: auto;
    padding: 8px var(--card-pad) var(--card-pad);
  }
  .body[hidden] {
    display: none;
  }
  .card.fills:not(.small) {
    flex: 1 1 auto;
    height: 100%;
  }
  .card.fills .body:not([hidden]) {
    display: flex;
    flex-direction: column;
  }
  footer {
    flex: none;
    padding: 6px var(--card-pad);
    border-top: 1px solid var(--panel-border);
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
  @media (prefers-reduced-motion: reduce) {
    .chevron {
      transition: none;
    }
  }
</style>
