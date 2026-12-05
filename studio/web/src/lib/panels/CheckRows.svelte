<script lang="ts">
  // Rows of `checks` in the panel card (design 8 of the page redesign): the checks of a thing,
  // the rows of a gate, or the checks of the mesh that are not good. A row is one line: the
  // mark of its state (the server gives it), its name (or, for a gate, its part as a link; for
  // the mesh, its part as a link and then its name, which can take a second line), its value
  // and the word of its state. The limit
  // and the message of the core are the hover text of the row; a row that is not good also
  // shows them under it. A cut name has its whole name as hover text. A row of an old solve
  // (the state `old`) is in the less strong colour and shows nothing under it.
  import Mark from "#lib/blocks/Mark.svelte";
  import type { Check } from "#lib/link/protocol.ts";
  import NameText from "./NameText.svelte";
  import { formatNumber } from "./thing.ts";

  type Props = {
    rows: readonly Check[];
    /** The words of the row (the name of the check, the part of a gate row). */
    label: (check: Check) => string;
    /** The act of a click on the label, or null: the label is words, not a link (a row with
     *  no part, a part with no row in the tree). Null: no row is a link. */
    pickOf?: ((check: Check) => (() => void) | null) | null;
    /** The words after the label, or null: none (the mesh: the name of the check after its
     *  part). */
    after?: ((check: Check) => string) | null;
  };
  let { rows, label, pickOf = null, after = null }: Props = $props();

  /** The hover text of a row: its limit, then the message of the core. */
  const hoverOf = (check: Check) =>
    [check.limit === null ? null : `limit ${check.limit}`, check.message]
      .filter((line) => line !== null && line !== "")
      .join("\n");
</script>

<ul class="check-rows">
  {#each rows as check, k (k)}
    {@const pick = pickOf === null ? null : pickOf(check)}
    {@const words = label(check)}
    <li
      class="check-row"
      class:check-bad={check.state !== "good" && check.state !== "old"}
      class:check-old={check.state === "old"}
      data-check={check.name}
      data-thing={check.thing ?? undefined}
      title={hoverOf(check) || undefined}
    >
      <Mark mark={check.mark} word={check.state} />
      {#snippet labelOf()}
        {#if pick !== null}
          <button
            type="button"
            class="check-link"
            title={`Select ${words}`}
            onclick={pick}
          >
            {words}
          </button>
        {:else}
          <span class="check-name" title={words}>{words}</span>
        {/if}
      {/snippet}
      {#if after === null}
        {@render labelOf()}
      {:else}
        <span class="check-words">
          {@render labelOf()}
          <span class="check-after"><NameText text={after(check)} /></span>
        </span>
      {/if}
      <span class="check-value">
        {check.value === null ? "" : formatNumber(check.value)}
      </span>
      <span class="check-state">{check.state}</span>
      {#if check.state !== "good" && check.state !== "old"}
        {#if check.limit !== null}
          <span class="check-more">limit {check.limit}</span>
        {/if}
        {#if check.message}
          <span class="check-more">{check.message}</span>
        {/if}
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
    min-height: var(--row-height);
    padding: 0 2px;
  }
  .check-bad {
    padding-bottom: 4px;
  }
  .check-old {
    color: var(--panel-muted);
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
  /* the part and then the name of the check: the name goes to a second line when the row is
     narrow (it breaks only after `_`) */
  .check-words {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    column-gap: 6px;
    min-width: 0;
  }
  .check-after {
    min-width: 0;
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
  /* the limit and the message of a row that is not good: under it, whole (they wrap) */
  .check-more {
    grid-column: 2 / -1;
    min-width: 0;
    overflow-wrap: anywhere;
    color: var(--panel-muted);
  }
</style>
