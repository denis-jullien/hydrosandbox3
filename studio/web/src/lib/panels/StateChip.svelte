<script lang="ts">
  // The state chip of the header (design 11 of the page redesign). With nothing that is not
  // good it is quiet: a tick and the words `all good`, and no button (an empty list would be a
  // control that does nothing). In a narrow window the tick stays alone (its hover text and
  // its name for a screen reader say `all good`), so that the crumb keeps the selected name
  // whole, as Quick find does. Else it is a button with a sign and `<n> not good`; a click
  // opens the list of what is not good (notgood.ts) in a popover. Each row has its sign (the
  // mark of the server; `fault` for an error of the text), its label and its detail. A row
  // with a link is a button: a click on it closes the list and runs it (`onrow`). A row with
  // no link (a check of no thing and no gate) is words. In the list the arrow keys move the
  // focus from row to row, as Tab does.
  import Mark from "#lib/blocks/Mark.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import type { NotGood } from "./notgood.ts";

  type Props = {
    rows: NotGood[];
    /** Run the row `row`: the text at the line of an error, else the row of its thing or of
     *  its gate. */
    onrow: (row: NotGood) => void;
    /** True while the list is open (the shell closes it at F9). */
    open?: boolean;
  };
  let { rows, onrow, open = $bindable(false) }: Props = $props();

  /** The sign of the chip: the mark of the first row (the server gives a mark to each row of
   *  `checks`). The list puts the errors and the failed checks first, so it is the worst sign
   *  of the list. No row: no sign (the chip says `all good`). */
  const sign = $derived(rows.length > 0 ? rows[0].mark : null);
  const count = $derived(`${rows.length} not good`);

  /** True when a click on the row does something. */
  const linked = (row: NotGood) => row.error !== null || row.row !== null;

  /** The hover text of a row: its whole label and detail (a long detail wraps). */
  const hover = (row: NotGood) =>
    row.detail === "" ? row.label : `${row.label}: ${row.detail}`;

  // A list with no row left (the errors are fixed) closes: it does not open again by itself
  // when a new row comes.
  $effect(() => {
    if (rows.length === 0) open = false;
  });

  function run(row: NotGood) {
    open = false;
    onrow(row);
  }

  /** The arrow keys move the focus to the next or the last row with a link. */
  function arrows(event: KeyboardEvent) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const here = event.currentTarget as HTMLElement;
    const buttons = [
      ...(here
        .closest("[data-panel]")
        ?.querySelectorAll<HTMLElement>("button[data-not-good-row]") ?? []),
    ];
    const at = buttons.indexOf(here);
    const step = event.key === "ArrowDown" ? 1 : -1;
    buttons[(at + step + buttons.length) % buttons.length]?.focus();
    event.preventDefault();
  }
</script>

<!-- the sign (a place of the same width also with no mark), the label, the detail -->
{#snippet rowWords(row: NotGood)}
  <span class="not-good-sign"><Mark mark={row.mark} /></span>
  <span class="not-good-label">{row.label}</span>
  {#if row.detail !== ""}
    <span class="not-good-detail">{row.detail}</span>
  {/if}
{/snippet}

<div class="state-chip" data-state-chip>
  {#if rows.length === 0}
    <span class="state-good">
      <Mark mark="checked" word="all good" />
      <span class="state-good-words" aria-hidden="true">all good</span>
    </span>
  {:else}
    <Popover bind:open>
      {#snippet trigger()}
        <Mark mark={sign} />
        <span class="state-count" class:state-fault={sign === "fault"}>
          {count}
        </span>
      {/snippet}
      <div class="not-good-list" data-panel="not-good">
        <h3 class="not-good-title">{count}</h3>
        <ul>
          {#each rows as row, k (k)}
            <li>
              {#if linked(row)}
                <button
                  type="button"
                  class="not-good-row"
                  data-not-good-row
                  title={hover(row)}
                  onclick={() => run(row)}
                  onkeydown={arrows}
                >
                  {@render rowWords(row)}
                </button>
              {:else}
                <div class="not-good-row" data-not-good-row title={hover(row)}>
                  {@render rowWords(row)}
                </div>
              {/if}
            </li>
          {/each}
        </ul>
      </div>
    </Popover>
  {/if}
</div>

<style>
  .state-chip {
    display: flex;
    flex: none; /* a band line beside it takes the ellipsis; the chip stays whole */
    align-items: center;
  }
  /* all good: quiet, the tick and the words in the less strong colour */
  .state-good {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 0 8px;
    color: var(--panel-muted);
    font-size: var(--font-size);
  }
  @media (max-width: 1279px) {
    .state-good {
      padding: 0;
    }
    .state-good-words {
      display: none;
    }
  }
  .state-count {
    font-size: var(--font-size);
  }
  .state-fault {
    color: var(--fault-text);
    font-weight: 600;
  }
  .not-good-list {
    max-width: min(460px, calc(100vw - 32px));
    color: var(--panel-text);
    font-size: var(--font-size);
    line-height: var(--line-height);
  }
  .not-good-title {
    margin: 0 0 4px;
    padding: 0 6px;
    color: var(--panel-muted);
    font-size: var(--font-size);
    font-weight: 600;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* a short table: the sign, the label, then the detail in the less strong colour under the
     label (it wraps) */
  .not-good-row {
    display: grid;
    grid-template-columns: 14px 1fr;
    column-gap: 8px;
    align-items: baseline;
    box-sizing: border-box;
    width: 100%;
    padding: 4px 6px;
    border-radius: var(--control-radius);
    text-align: left;
    white-space: normal;
  }
  .not-good-sign {
    display: inline-flex;
    align-self: center;
  }
  button.not-good-row {
    cursor: pointer;
  }
  button.not-good-row:hover {
    background: var(--hover-background);
  }
  button.not-good-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .not-good-label {
    font-weight: 500;
    overflow-wrap: anywhere;
  }
  .not-good-detail {
    grid-column: 2;
    color: var(--panel-muted);
    overflow-wrap: anywhere;
  }
</style>
