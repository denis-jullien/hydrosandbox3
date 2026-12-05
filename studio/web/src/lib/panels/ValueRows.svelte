<script lang="ts">
  // The rows of a thing in the panel card: at the left the label, at the right the text of the
  // value with its unit, as the server gives them (the page computes no number). A long text
  // goes to a line of its own below the label, and wraps there; a long label takes the
  // ellipsis. The hover text of a row is its label and its text.
  import type { Row } from "#lib/link/protocol.ts";

  type Props = { rows: readonly Row[] };
  let { rows }: Props = $props();
</script>

<ul class="value-rows">
  {#each rows as row, k (k)}
    <li
      class="value-row"
      data-row={row.label}
      title={`${row.label}: ${row.text}`}
    >
      <span class="value-label">{row.label}</span>
      <span class="value-text">{row.text}</span>
    </li>
  {/each}
</ul>

<style>
  .value-rows {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* the label at the left, the text at the right; a text with no room beside the label goes
     to the next line (the flex line wraps) and takes the whole width */
  .value-row {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    column-gap: 12px;
    min-height: var(--row-height);
    padding: 4px 2px;
    box-sizing: border-box;
  }
  .value-row + .value-row {
    border-top: 1px solid var(--hover-background);
  }
  .value-label {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--panel-muted);
  }
  .value-text {
    flex: 1 1 auto;
    min-width: 0;
    overflow-wrap: anywhere;
    text-align: end;
    font-family: var(--font-numbers);
  }
</style>
