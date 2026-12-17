<script lang="ts">
  // The layers card (design 10 of the page redesign): a small card that opens from the button
  // `Layers` of the bar of the view. It holds the layers of all parts, and each reference with
  // its groups. It says in words when things are isolated, with a button that shows all again.
  // The layers of one part are switches of the ribbon when that part is selected (design 10).
  // A layer that this slice does not draw (points) has no switch: it would do nothing. The
  // layer of the marks of the mass, the radars and the propellers is apart (design 13.2).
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
  };
  let { layers, references }: Props = $props();

  const WORDS: Record<LayerName, string> = {
    loft: "Loft",
    lattice: "Lattice",
    outlines: "Section outlines",
    frames: "Frames and axes",
    hinges: "Hinge lines of flaps",
    points: "Points",
    mass: "Mass and sensors",
    grid: "Grid and axes",
    water: "Water plane", // a switch of the ribbon on the row Plant of LIVE (ribbon.ts)
  };
  /** The layers that the view draws. */
  const SHOWN = LAYER_NAMES.filter((layer) => !NOT_DRAWN.includes(layer));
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
  {#each SHOWN as layer (layer)}
    <Switch
      label={WORDS[layer]}
      checked={layers.visibleOf(layer)}
      onchange={(on) => layers.set(layer, on)}
    />
  {/each}

  <h3>Marks</h3>
  {#each ["mass", "grid"] as const as layer (layer)}
    <Switch
      label={WORDS[layer]}
      checked={layers.visibleOf(layer)}
      onchange={(on) => layers.set(layer, on)}
    />
  {/each}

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
