<script lang="ts">
  // The key rows of a group of the panel card (design 8 of the page redesign): at the left the
  // key as the file writes it, at the right its text, the result of a formula as `= <result>`
  // and the chip of its origin. A typed value has no chip (ruling L4: a chip on each row hides
  // the rows that are not typed); the word `typed` is in the hover text of its row. No unit
  // column: the unit is in the name of the key. A long text (a formula) goes to a line of its
  // own below the key, and wraps there; a long key takes the ellipsis. The hover text of a row
  // is its whole key, its text, its result and its origin. A marked row (the value
  // of the selection) has the ground of the selection and comes into view. With `onpick`, a
  // row is a button. A value of a piece has a second line: the file and the line of the value
  // in effect, and the text of the piece that it replaces. With `placeLink` (rows that are not
  // buttons), that second line is a link (the accent): the card of Placement goes to the craft
  // tab at that line. The chip is on the first line of its row, also when the text wraps.
  import { tick } from "svelte";
  import Chip from "#lib/blocks/Chip.svelte";
  import type { KeyRow } from "./thing.ts";

  type Props = {
    rows: readonly KeyRow[];
    /** The key on the screen (`servo` for `flaps.port_half.servo`); null: the key. */
    label?: ((key: string) => string) | null;
    /** The key of the marked row, or null. */
    marked?: string | null;
    /** A click on a row; null: the rows are not buttons. */
    onpick?: ((key: string) => void) | null;
    /** The place line of a row as a link (only when `onpick` is null): its hover text and
     *  what a click does with the key of the row. Null: the place line is words. */
    placeLink?: { title: string; go: (key: string) => void } | null;
  };
  let {
    rows,
    label = null,
    marked = null,
    onpick = null,
    placeLink = null,
  }: Props = $props();

  let list: HTMLElement;

  $effect(() => {
    if (marked === null) return;
    void tick().then(() =>
      list
        ?.querySelector("[data-marked]")
        ?.scrollIntoView({ block: "nearest" }),
    );
  });

  /** The origin that has no chip: the most of the rows are typed. */
  const PLAIN = "typed";

  /** The hover text of a row: `flaps.port_half.eta.0: 1 - flap_eta = 0.0216165 (formula)`. */
  const hoverOf = (row: KeyRow) =>
    `${row.key}: ${row.text}` +
    (row.result === null ? "" : ` = ${row.result}`) +
    (row.origin === null ? "" : ` (${row.origin})`) +
    (row.place === null ? "" : `, ${row.place}`) +
    (row.replaces === null ? "" : `, replaces ${row.replaces}`);
</script>

{#snippet cells(row: KeyRow)}
  {@const shown = label === null ? row.key : label(row.key)}
  <span class="key-main">
    <span class="key-name">{shown}</span>
    <span class="key-value">
      <span class="key-text">
        {row.text}
      </span>{#if row.result !== null}{" "}<span class="key-result">
          = {row.result}
        </span>{/if}
    </span>
    {#if row.place !== null}
      <span class="key-place" data-place>
        {#if placeLink !== null && onpick === null}<button
            type="button"
            class="key-place-link"
            title={placeLink.title}
            onclick={() => placeLink.go(row.key)}
          >
            {row.place}
          </button>{:else}{row.place}{/if}{#if row.replaces !== null}{" "}<span
            class="key-replaces"
          >
            replaces {row.replaces}
          </span>{/if}
      </span>
    {/if}
  </span>
  <span class="key-origin">
    {#if row.origin !== null && row.origin !== PLAIN}<Chip
        text={row.origin}
      />{/if}
  </span>
{/snippet}

<ul class="key-rows" bind:this={list}>
  {#each rows as row (row.key)}
    <li
      class="key-row"
      class:key-marked={row.key === marked}
      data-key={row.key}
      data-marked={row.key === marked ? "" : undefined}
      aria-current={row.key === marked ? "true" : undefined}
    >
      {#if onpick !== null}
        <button
          type="button"
          class="key-cells"
          title={hoverOf(row)}
          onclick={() => onpick(row.key)}
        >
          {@render cells(row)}
        </button>
      {:else}
        <div class="key-cells" title={hoverOf(row)}>{@render cells(row)}</div>
      {/if}
    </li>
  {/each}
</ul>

<style>
  /* one grid for all rows (each row is a subgrid): the chips of the rows have one column, so
     the texts end at one line */
  .key-rows {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    column-gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .key-row,
  .key-cells {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: subgrid;
  }
  .key-row + .key-row {
    border-top: 1px solid var(--hover-background);
  }
  .key-cells {
    align-items: center;
    min-height: var(--row-height);
    padding: 0 2px;
    text-align: start;
  }
  button.key-cells {
    border-radius: var(--control-radius);
    cursor: pointer;
  }
  button.key-cells:hover {
    background: var(--hover-background);
  }
  button.key-cells:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  /* the marked row: the chosen ground and a bar at its left (a shape, not a colour only) */
  .key-marked {
    background: var(--chosen-background);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  /* the key at the left, the text at the right; a text with no room beside the key goes to
     the next line (the flex line wraps) and takes the whole width */
  .key-main {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 12px;
    min-width: 0;
    padding: 4px 0;
  }
  .key-name {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: var(--font-numbers);
    color: var(--panel-muted);
  }
  .key-marked .key-name {
    color: var(--panel-text);
  }
  .key-value {
    flex: 1 1 auto;
    min-width: 0;
    overflow-wrap: anywhere;
    text-align: end;
    font-family: var(--font-numbers);
  }
  .key-place {
    flex: 1 0 100%;
    color: var(--panel-muted);
    font-family: var(--font-numbers);
  }
  .key-result {
    color: var(--panel-muted);
    white-space: nowrap;
  }
  /* the chip is on the first line of the row: a box of one row height at the top */
  .key-origin {
    display: flex;
    align-self: start;
    align-items: center;
    justify-content: flex-end;
    height: var(--row-height);
    min-width: 0;
  }
  .key-place-link {
    color: var(--accent);
    font-family: var(--font-numbers);
    cursor: pointer;
  }
  .key-place-link:hover {
    text-decoration: underline;
  }
  .key-place-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
</style>
