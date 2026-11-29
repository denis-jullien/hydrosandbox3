<script lang="ts">
  // The texts of the pointer over the view (design 9.5): the name of the thing under the cursor
  // beside it, and the small box of a pick on a reference near its point, with the group and
  // the point in body axes (3 decimals; the full values in its title) and a button Close.
  // Both are opaque, with text of 13 px or more. The name does not take the pointer (it must
  // not hide the canvas from the hover); the box takes it, so a click on the box does not
  // reach the view.
  import Button from "#lib/blocks/Button.svelte";
  import {
    beside,
    type Label,
    type PointBox,
  } from "#lib/state/pointed.svelte.ts";

  type Props = {
    hover: Label | null;
    box: PointBox | null;
    /** The place of the point of the box on the screen, CSS pixels of the window. */
    boxAt: { x: number; y: number } | null;
    onclose: () => void;
  };
  let { hover, box, boxAt, onclose }: Props = $props();

  /** The gap between the cursor or the point and the text, CSS pixels. */
  const OFFSET = 14;
  /** The size of the dot at the point of the box, CSS pixels. */
  const DOT = 10;

  let hoverSize = $state({ w: 0, h: 0 });
  let boxSize = $state({ w: 0, h: 0 });
  let innerWidth = $state(1);
  let innerHeight = $state(1);
  const window = $derived({ w: innerWidth, h: innerHeight });
  const hoverPlace = $derived(
    hover && beside(hover, hoverSize, window, OFFSET),
  );
  const boxPlace = $derived(boxAt && beside(boxAt, boxSize, window, OFFSET));
</script>

<svelte:window
  bind:innerWidth
  bind:innerHeight
/><!-- the room for the texts -->

{#if hover && hoverPlace}
  <div
    class="hover"
    data-hover
    style:left={`${hoverPlace.x}px`}
    style:top={`${hoverPlace.y}px`}
    bind:clientWidth={hoverSize.w}
    bind:clientHeight={hoverSize.h}
  >
    {hover.text}
  </div>
{/if}

{#if box && boxAt}
  <div
    class="dot"
    style:left={`${boxAt.x - DOT / 2}px`}
    style:top={`${boxAt.y - DOT / 2}px`}
  ></div>
  <div
    class="box"
    role="status"
    data-point-box
    style:left={`${boxPlace!.x}px`}
    style:top={`${boxPlace!.y}px`}
    bind:clientWidth={boxSize.w}
    bind:clientHeight={boxSize.h}
  >
    <span class="sign" aria-hidden="true">+</span>
    <span class="text" title={box.title}>{box.text}</span>
    <Button label="Close" onclick={onclose} />
  </div>
{/if}

<style>
  .hover,
  .box {
    position: fixed;
    background: var(--panel-background);
    color: var(--panel-text);
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size-small);
    white-space: nowrap;
  }
  .hover {
    padding: 2px 6px;
    pointer-events: none; /* not a panel: the canvas keeps the hover */
  }
  .box {
    display: flex;
    align-items: center;
    gap: var(--gap);
    padding: 4px 4px 4px 8px;
    font-size: var(--font-size);
  }
  .dot {
    position: fixed;
    width: 10px;
    height: 10px;
    box-sizing: border-box;
    border-radius: 50%;
    background: var(--accent);
    border: 2px solid var(--panel-background);
    pointer-events: none; /* a mark of the point, not a panel */
  }
  .sign {
    color: var(--accent);
    font-weight: bold;
  }
</style>
