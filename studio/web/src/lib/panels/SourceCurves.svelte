<script lang="ts">
  // The four curves of a `.foil` file along the span (design 8): the chord, the sweep (the
  // forward place of the leading edge from the origin of the file), the twist and the index of
  // the section, each in a small drawing of SVG lines with the tokens of the page. Each element
  // of a part is one line: x is the place along the span of its part, from the start of the
  // part (`span_m`). The worker makes each number (source.ts); the drawing gives the smallest and
  // the largest value of each curve as words.
  import type { SourceData } from "#lib/link/session.svelte.ts";
  import { CURVES, curvePaths } from "./source.ts";

  type Props = { source: SourceData };
  let { source }: Props = $props();

  /** The size of a drawing in its own units (the SVG scales to the width of the card). */
  const BOX = { w: 300, h: 56 };
  const PAD = 3;
  const number = (value: number) =>
    Number.isFinite(value)
      ? value.toLocaleString("en-US", { maximumSignificantDigits: 4 })
      : "";
  const curves = $derived(
    CURVES.map((curve) => ({
      ...curve,
      drawing: curvePaths(source, curve.name, BOX),
    })),
  );
</script>

<div class="source-curves">
  {#each curves as curve (curve.name)}
    <figure class="curve" data-curve={curve.name}>
      <figcaption class="curve-title">
        <span class="curve-name">{curve.label} ({curve.unit})</span>
        <span class="curve-range">
          {number(curve.drawing.low)} to {number(curve.drawing.high)}
        </span>
      </figcaption>
      <svg
        class="curve-box"
        viewBox={`${-PAD} ${-PAD} ${BOX.w + 2 * PAD} ${BOX.h + 2 * PAD}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${curve.label} along the span`}
      >
        <rect
          class="curve-ground"
          x={-PAD}
          y={-PAD}
          width={BOX.w + 2 * PAD}
          height={BOX.h + 2 * PAD}
        />
        {#each curve.drawing.lines as line, k (k)}
          <path class="curve-line" d={line.d}>
            <title>{line.element.name} ({line.element.part})</title>
          </path>
        {/each}
      </svg>
    </figure>
  {/each}
  <p class="curves-axis">
    x: the place along the span of each part, from its start
  </p>
</div>

<style>
  .source-curves {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .curve {
    margin: 0;
  }
  .curve-title {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    color: var(--panel-muted);
  }
  .curve-name {
    color: var(--panel-text);
  }
  .curve-box {
    display: block;
    width: 100%;
    height: 56px;
  }
  .curve-ground {
    fill: var(--view-background);
    stroke: var(--panel-border);
    stroke-width: 1;
    vector-effect: non-scaling-stroke;
  }
  .curve-line {
    fill: none;
    stroke: var(--accent);
    stroke-width: 1.5;
    vector-effect: non-scaling-stroke;
  }
  .curves-axis {
    margin: 0;
    color: var(--panel-muted);
  }
</style>
