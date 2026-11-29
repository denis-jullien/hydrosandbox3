<script lang="ts">
  // Rows of `checks` in the panel card (design 8 of the page redesign): the checks of a thing,
  // or the rows of a gate. A row has the state as a mark and a word, its name (or, for a
  // gate, its part as a link), its value, and its limit on a second line. The message of the
  // core is the hover text of the row. A long limit takes the ellipsis; its hover text is the
  // whole limit.
  import Mark from "#lib/blocks/Mark.svelte";
  import type { Check } from "#lib/link/protocol.ts";
  import { formatNumber, markOf } from "./thing.ts";

  type Props = {
    rows: readonly Check[];
    /** The words of the row (the name of the check, the part of a gate row). */
    label: (check: Check) => string;
    /** A click on the label; null: the label is words, not a link. */
    onpick?: ((check: Check) => void) | null;
  };
  let { rows, label, onpick = null }: Props = $props();
</script>

<ul class="check-rows">
  {#each rows as check, k (k)}
    <li
      class="check-row"
      data-check={check.name}
      data-thing={check.thing ?? undefined}
      title={check.message ?? undefined}
    >
      <Mark mark={markOf(check.state)} word={check.state} />
      {#if onpick !== null}
        <button
          type="button"
          class="check-link"
          title={`Select ${label(check)}`}
          onclick={() => onpick(check)}
        >
          {label(check)}
        </button>
      {:else}
        <span class="check-name">{label(check)}</span>
      {/if}
      <span class="check-value">
        {check.value === null ? "" : formatNumber(check.value)}
      </span>
      <span class="check-state">{check.state}</span>
      {#if check.limit !== null}
        <span class="check-limit" title={check.limit}>{check.limit}</span>
      {/if}
    </li>
  {/each}
</ul>

<style>
  /* one grid for all rows (each row is a subgrid): the values and the words of the rows are
     in columns */
  .check-rows {
    display: grid;
    grid-template-columns: 14px minmax(0, 1fr) auto auto;
    column-gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .check-row {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: subgrid;
    align-items: center;
    padding: 4px 2px;
  }
  .check-row + .check-row {
    border-top: 1px solid var(--hover-background);
  }
  .check-name,
  .check-link {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .check-link {
    justify-self: start;
    max-width: 100%;
    color: var(--accent);
    text-align: start;
    cursor: pointer;
  }
  .check-link:hover {
    text-decoration: underline;
  }
  .check-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
  .check-value {
    font-family: var(--font-numbers);
    text-align: end;
    white-space: nowrap;
  }
  .check-state {
    color: var(--panel-muted);
    white-space: nowrap;
  }
  .check-limit {
    grid-column: 2 / -1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--panel-muted);
  }
</style>
