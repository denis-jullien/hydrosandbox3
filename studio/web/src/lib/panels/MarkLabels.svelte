<script lang="ts">
  // The numbers beside the mass marks in the view (design 13.2 of the page redesign): the total
  // mass beside the disc of the total centre of gravity, the mass of a selected point mass
  // beside its ball. The look is that of the name under the pointer (PickLabels.svelte): an
  // opaque block, text of 13 px. The page gives the text and the place of each mark after each
  // frame (view/drawing.ts, `labels`), and the rectangles that the cards and the bars cover,
  // with the area of the view cube and the triad while it shows (view/cube.ts, `labelCovers`).
  // A label goes beside its mark, never on a card or on the cube and the triad, and not on
  // another mark of its thing (view/mass_labels.ts, `labelPlace`); with no free side it does
  // not show. The page puts this block under the cards. A label does not take the pointer: the
  // canvas keeps the hover
  // and the pick.
  import { untrack } from "svelte";
  import type { Rect } from "#lib/view/camera.ts";
  import { labelPlace, type MarkLabel } from "#lib/view/mass_labels.ts";

  type Props = { labels: readonly MarkLabel[]; covered: readonly Rect[] };
  let { labels, covered }: Props = $props();

  type Box = { w: number; h: number };
  const NO_SIZE: Box = { w: 0, h: 0 };
  /** The size of each label with its border, by the key of its thing (0 before its first
   *  measure). Only the labels that show have an entry. */
  let sizes = $state<Record<string, Box>>({});
  let innerWidth = $state(1);
  let innerHeight = $state(1);
  const windowSize = $derived({ w: innerWidth, h: innerHeight });

  // Drop the size of each label that went. A label that comes back measures again.
  $effect(() => {
    const shown = new Set(labels.map((label) => label.key));
    const kept = untrack(() => sizes);
    if (Object.keys(kept).every((key) => shown.has(key))) return;
    sizes = Object.fromEntries(
      Object.entries(kept).filter(([key]) => shown.has(key)),
    );
  });

  const sizeOf = (key: string): Box => sizes[key] ?? NO_SIZE;
  /** The place of a label that has its size, or null. */
  const placeOf = (label: MarkLabel) => {
    const size = sizeOf(label.key);
    if (size.w === 0 || size.h === 0) return null;
    return labelPlace(
      label,
      label.clear,
      size,
      windowSize,
      covered,
      label.avoid,
    );
  };
</script>

<svelte:window bind:innerWidth bind:innerHeight />

{#each labels as label (label.key)}
  {@const place = placeOf(label)}
  <div
    class="mark-label"
    class:placed={place !== null}
    data-mark-label={label.key}
    aria-hidden="true"
    style:left={`${Math.round(place?.x ?? 0)}px`}
    style:top={`${Math.round(place?.y ?? 0)}px`}
    bind:offsetWidth={
      () => sizeOf(label.key).w,
      (w) => (sizes[label.key] = { ...sizeOf(label.key), w })
    }
    bind:offsetHeight={
      () => sizeOf(label.key).h,
      (h) => (sizes[label.key] = { ...sizeOf(label.key), h })
    }
  >
    {label.text}
  </div>
{/each}

<style>
  .mark-label {
    position: fixed;
    visibility: hidden; /* until it has its size and a free place */
    padding: 1px 6px;
    background: var(--panel-background);
    color: var(--panel-text);
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    font-family: var(--font-numbers);
    font-size: var(--font-size);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    pointer-events: none; /* not a panel: the canvas keeps the hover and the pick */
  }
  .mark-label.placed {
    visibility: visible;
  }
</style>
