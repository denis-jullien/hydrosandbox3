<script lang="ts">
  // The layers panel at the foot of the left side (design 9.5): the layers of all parts, of
  // the selected part, and of each reference and its groups. It says in words when things are
  // isolated, with a button that shows all again.
  import Button from "#lib/blocks/Button.svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Switch from "#lib/blocks/Switch.svelte";
  import type { ReferenceData } from "#lib/link/session.svelte.ts";
  import {
    LAYER_NAMES,
    NOT_DRAWN,
    type LayerName,
    type Layers,
  } from "#lib/state/layers.svelte.ts";
  import { displayName } from "./thing.ts";

  type Props = {
    layers: Layers;
    references: ReadonlyMap<string, ReferenceData>;
    /** The one selected part, or null. */
    part: string | null;
    small?: boolean;
    width?: number;
    /** The largest height of the card (a CSS length); its body scrolls. */
    maxHeight?: string;
  };
  let {
    layers,
    references,
    part,
    small = $bindable(false),
    width = $bindable(260),
    maxHeight,
  }: Props = $props();

  const WORDS: Record<LayerName, string> = {
    loft: "Loft",
    lattice: "Lattice",
    outlines: "Section outlines",
    frames: "Frames and axes",
    hinges: "Hinge lines of flaps",
    points: "Points",
  };
  /** The layers that a part can set for itself in this panel. */
  const PART_LAYERS: LayerName[] = ["loft", "lattice", "outlines", "hinges"];
</script>

<div class="panel" data-panel="layers" style:max-height={maxHeight}>
  <Card title="Layers" bind:small bind:width minWidth={240} maxWidth={520}>
    {#if layers.isolated}
      <div class="isolated" role="status">
        <span>
          <span aria-hidden="true">◆</span>
          isolated: {layers.isolated.map(displayName).join(", ")}
        </span>
        <Button
          label="Show all"
          ariaLabel="Show all: end the isolation"
          onclick={() => layers.showAll()}
        />
      </div>
    {/if}

    <h3>All parts</h3>
    {#each LAYER_NAMES as layer (layer)}
      <Switch
        label={WORDS[layer]}
        checked={layers.visibleOf(layer)}
        disabled={NOT_DRAWN.includes(layer)}
        reason={NOT_DRAWN.includes(layer) ? "not in this step" : undefined}
        onchange={(on) => layers.set(layer, on)}
      />
    {/each}

    {#if part !== null}
      <h3>Only {part}</h3>
      {#each PART_LAYERS as layer (layer)}
        <Switch
          label={WORDS[layer]}
          checked={layers.visibleOf(layer, part)}
          onchange={(on) => layers.set(layer, on, part)}
        />
      {/each}
      {#if Object.keys(layers.ofPart(part)).length > 0}
        <Button
          label="Same as all"
          ariaLabel={`Same as all: ${part} follows the layers of all parts`}
          onclick={() => layers.clearPart(part)}
        />
      {/if}
    {/if}

    {#if references.size > 0}
      <h3>References</h3>
      {#each [...references] as [name, { message }] (name)}
        {#if "error" in message}
          <p class="fault">✗ {name}: error, {message.error.message}</p>
        {:else}
          <Switch
            label={name}
            checked={layers.referenceVisible(name)}
            onchange={(on) => layers.setReference(name, on)}
          />
          <div class="groups">
            {#each message.groups as group (group.name)}
              <Switch
                label={`${group.name} (${group.count} triangles)`}
                checked={layers.groupVisible(name, group.name)}
                onchange={(on) => layers.setGroup(name, group.name, on)}
              />
            {/each}
          </div>
        {/if}
      {/each}
    {/if}
  </Card>
</div>

<style>
  /* the card is not higher than this box: its body scrolls */
  .panel {
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  h3 {
    margin: 8px 0 2px;
    font-size: var(--font-size);
    font-weight: 600; /* the reset of Tailwind takes the weight of a heading away */
  }
  .groups {
    padding-left: 22px;
  }
  .isolated {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 4px 6px;
    border: 2px solid var(--band-border);
    border-radius: 6px;
    background: var(--band-background);
    color: var(--band-text);
  }
  .fault {
    margin: 4px 0;
    color: var(--fault-text);
  }
</style>
