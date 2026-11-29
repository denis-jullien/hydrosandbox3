<script lang="ts">
  // The bar of the view, at the top centre of the free strip: the fit, the five views, and the
  // switch between the perspective and the orthographic camera.
  import Button from "#lib/blocks/Button.svelte";
  import Segmented from "#lib/blocks/Segmented.svelte";
  import type { PresetName } from "#lib/view/camera.ts";

  type Props = {
    ortho: boolean;
    onfit: () => void;
    onpreset: (name: PresetName) => void;
    oncamera: (ortho: boolean) => void;
  };
  let { ortho, onfit, onpreset, oncamera }: Props = $props();

  const VIEWS: { name: PresetName; label: string; ariaLabel: string }[] = [
    { name: "top", label: "Top", ariaLabel: "Top: look down on the craft" },
    { name: "side", label: "Side", ariaLabel: "Side: look from starboard" },
    { name: "front", label: "Front", ariaLabel: "Front: look from ahead" },
    { name: "back", label: "Back", ariaLabel: "Back: look from astern" },
    {
      name: "three_quarter",
      label: "3/4",
      ariaLabel: "3/4: look from ahead, starboard and above",
    },
  ];
  const CAMERAS = [
    { value: "perspective", label: "Perspective" },
    { value: "orthographic", label: "Orthographic" },
  ];
</script>

<nav class="bar" aria-label="view" data-covers>
  <Button label="Fit" ariaLabel="Fit: show all of the craft" onclick={onfit} />
  <span class="gap" aria-hidden="true"></span>
  {#each VIEWS as view (view.name)}
    <Button
      label={view.label}
      ariaLabel={view.ariaLabel}
      onclick={() => onpreset(view.name)}
    />
  {/each}
  <span class="gap" aria-hidden="true"></span>
  <Segmented
    ariaLabel="camera"
    options={CAMERAS}
    value={ortho ? "orthographic" : "perspective"}
    onchange={(value) => oncamera(value === "orthographic")}
  />
</nav>

<style>
  .bar {
    display: flex;
    pointer-events: auto;
    align-items: center;
    gap: 4px;
    padding: 6px 8px;
    border-radius: 10px;
    background: var(--panel-background);
    color: var(--panel-text);
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size);
    white-space: nowrap;
    /* a narrow strip: the bar wraps to two rows; no button goes out of the window */
    flex-wrap: wrap;
    justify-content: center;
    max-width: 100%;
    box-sizing: border-box;
  }
  .gap {
    width: 8px;
  }
</style>
