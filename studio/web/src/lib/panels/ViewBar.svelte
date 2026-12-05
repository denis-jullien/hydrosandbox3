<script lang="ts">
  // The bar of the view, at the top centre of the free strip (design 10 of the page
  // redesign): the fit, the five views, the switch between the perspective and the
  // orthographic camera, and the button `Layers` that opens the layers card. The button says
  // `isolated` when things are isolated: the card has the way back. Quick find runs the same
  // functions (page_tools.ts, which also holds the views). In a narrow strip the bar
  // has two rows: the views, then the camera and the layers. The box around the bar takes the
  // width of the strip; the bar is at its centre and is as wide as its buttons. In a strip
  // narrower than the camera control with its full words, the control shows short words.
  import Button from "#lib/blocks/Button.svelte";
  import Chip from "#lib/blocks/Chip.svelte";
  import Icon from "#lib/blocks/Icon.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import Segmented from "#lib/blocks/Segmented.svelte";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import type { Layers } from "#lib/state/layers.svelte.ts";
  import type { PresetName } from "#lib/view/camera.ts";
  import LayersCard from "./LayersCard.svelte";
  import { VIEWS } from "./page_tools.ts";

  type Props = {
    ortho: boolean;
    onfit: () => void;
    onpreset: (name: PresetName) => void;
    oncamera: (ortho: boolean) => void;
    layers: Layers;
    references: ReadonlyMap<string, ReferenceData>;
    /** True while the layers card is open. The page closes it when F9 hides the cards. */
    layersOpen?: boolean;
  };
  let {
    ortho,
    onfit,
    onpreset,
    oncamera,
    layers,
    references,
    layersOpen = $bindable(false),
  }: Props = $props();

  const CAMERAS = [
    { value: "perspective", label: "Perspective", short: "Persp" },
    { value: "orthographic", label: "Orthographic", short: "Ortho" },
  ];
</script>

<div class="view-strip">
  <nav class="view-tools" aria-label="view" data-covers>
    <span class="tools-group">
      <Button
        quiet
        label="Fit"
        ariaLabel="Fit: show all of the craft"
        onclick={onfit}
      />
      <span class="tools-rule" aria-hidden="true"></span>
      {#each VIEWS as view (view.name)}
        <Button
          quiet
          label={view.label}
          ariaLabel={view.words}
          onclick={() => onpreset(view.name)}
        />
      {/each}
    </span>
    <span class="tools-group">
      <Segmented
        ariaLabel="camera"
        options={CAMERAS}
        value={ortho ? "orthographic" : "perspective"}
        onchange={(value) => oncamera(value === "orthographic")}
      />
      <span class="tools-rule" aria-hidden="true"></span>
      <Popover bind:open={layersOpen}>
        {#snippet trigger()}
          <Icon name="layers" />
          Layers
          {#if layers.isolated}<Chip text="isolated" tone="accent" />{/if}
        {/snippet}
        <LayersCard {layers} {references} />
      </Popover>
    </span>
  </nav>
</div>

<style>
  .view-strip {
    container-type: inline-size;
    display: flex;
    justify-content: safe center;
    pointer-events: none; /* beside the bar is the view */
  }
  .view-tools {
    display: flex;
    pointer-events: auto;
    align-items: center;
    /* no button goes out of the window, also in a strip narrower than one group */
    flex-wrap: wrap;
    justify-content: center;
    gap: 4px 12px;
    box-sizing: border-box;
    max-width: 100%;
    padding: 3px 4px;
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
    background: var(--panel-background);
    color: var(--panel-text);
    box-shadow: var(--card-shadow);
    font-size: var(--font-size);
    white-space: nowrap;
  }
  .tools-group {
    display: flex;
    align-items: center;
    gap: 2px;
  }
  .tools-rule {
    align-self: stretch;
    width: 1px;
    margin: 4px 4px;
    background: var(--panel-border);
  }
  /* A strip narrower than the bar in one row (about 570 px): two rows, each as wide as its
     buttons. (A row that wraps takes the whole width of the strip.) */
  @container (max-width: 590px) {
    .view-tools {
      flex-direction: column;
      flex-wrap: nowrap;
    }
    .tools-group {
      flex-wrap: wrap;
      justify-content: center;
    }
  }
  /* A strip narrower than the camera control with its full words (183 px), the padding and
     the border of the bar (10 px) and a margin for the type: the short words. Each control
     then stays inside the bar, and the bar stays off the cards. */
  @container (max-width: 200px) {
    .view-tools :global(.segment-long) {
      display: none;
    }
    .view-tools :global(.segment-short) {
      display: inline;
    }
  }
</style>
