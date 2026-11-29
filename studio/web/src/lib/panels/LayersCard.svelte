<script lang="ts">
  // The layers card (design 10 of the page redesign): a small card that opens from the button
  // `Layers` of the bar of the view. It holds the layers of all parts, of the selected part,
  // and of each reference and its groups. It says in words when things are isolated, with a
  // button that shows all again.
  import Button from "#lib/blocks/Button.svelte";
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
  };
  let { layers, references, part }: Props = $props();

  const WORDS: Record<LayerName, string> = {
    loft: "Loft",
    lattice: "Lattice",
    outlines: "Section outlines",
    frames: "Frames and axes",
    hinges: "Hinge lines of flaps",
    points: "Points",
  };
  /** The layers that a part can set for itself in this card. */
  const PART_LAYERS: LayerName[] = ["loft", "lattice", "outlines", "hinges"];
</script>

<div class="layers-card" data-panel="layers">
  {#if layers.isolated}
    <div class="layers-isolated" role="status">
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
        <p class="layer-fault">✗ {name}: error, {message.error.message}</p>
      {:else}
        <Switch
          label={name}
          checked={layers.referenceVisible(name)}
          onchange={(on) => layers.setReference(name, on)}
        />
        <div class="layer-groups">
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
</div>

<style>
  /* The card opens below the bar of the view and ends above the foot line; it scrolls. Its
     largest height is the window less the header, the ribbon, the bar of the view and the
     foot line, and less six gaps: one above the bar, one above the foot line, three for the
     popover around the card (its offset of 4 px and its padding of 10 px two times) and one
     of margin. The card is at the end of the document, not in the shell: it reads the tokens
     of the root. Its width is the width of the tree card and 40 px for the second level of
     the switches of a reference. */
  .layers-card {
    box-sizing: border-box;
    width: calc(var(--tree-width) + 40px);
    max-height: calc(
      100vh - var(--header-height) - var(--ribbon-height) -
        var(--view-bar-height) - var(--foot-height) - 6 * var(--gap)
    );
    overflow: auto;
    padding: 2px 4px;
    color: var(--panel-text);
    font-size: var(--font-size);
    line-height: var(--line-height);
  }
  h3 {
    margin: 8px 0 2px;
    font-size: var(--font-size);
    font-weight: 600; /* the reset of Tailwind takes the weight of a heading away */
  }
  h3:first-child {
    margin-top: 0;
  }
  .layer-groups {
    padding-left: 22px;
  }
  .layers-isolated {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
    padding: 4px 6px;
    border: 1px solid var(--band-border);
    border-radius: var(--control-radius);
    background: var(--band-background);
    color: var(--band-text);
  }
  .layer-fault {
    margin: 4px 0;
    color: var(--fault-text);
  }
</style>
