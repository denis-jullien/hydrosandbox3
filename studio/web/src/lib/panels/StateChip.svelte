<script lang="ts">
  // The state chip of the header (design 11 of the page redesign). With nothing that is not
  // good it is quiet: a tick and the words `all good`, and no button (an empty list would be a
  // control that does nothing). In a narrow window the tick stays alone (its hover text and its
  // name for a screen reader say `all good`), so that the crumb keeps the selected name whole,
  // as Quick find does. Else it is a button with a sign and words (notgood.ts `chipOf`):
  // `<n> not good` for the bad items, `checking` while items wait and none is bad, the busy
  // sign while an item waits, `<n> warning(s)` with the sign ⚠ when only warnings are left. A
  // click opens the list (notgood.ts) in a popover. Each row has its sign (the mark of the
  // server; `fault` for the error of the craft file; ⚠ for a warning of the mesh), its label
  // and its detail. A row with a link is a button: a click on it closes the list and runs it (`onrow`).
  // A row with no link (an error, a check of no thing and no gate) is words. In the list the
  // arrow keys move the focus from row to row, as Tab does.
  import Mark from "#lib/blocks/Mark.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import { chipOf, type NotGood } from "./notgood.ts";

  type Props = {
    rows: NotGood[];
    /** Run the row `row`: select the row of its thing or of its gate. */
    onrow: (row: NotGood) => void;
    /** True while the list is open (the shell closes it at F9). */
    open?: boolean;
  };
  let { rows, onrow, open = $bindable(false) }: Props = $props();

  /** The sign and the words of the chip; null with no row (the chip says `all good`). */
  const chip = $derived(chipOf(rows));
  /** The words are in the fault colour when the worst row is a fault (the list puts the
   *  errors and the failed checks first). */
  const fault = $derived(rows.length > 0 && rows[0].mark === "fault");

  /** True when a click on the row does something. */
  const linked = (row: NotGood) => row.row !== null;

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
{#snippet warningSign()}
  <span class="warning-sign" role="img" aria-label="warning" title="warning">
    ⚠
  </span>
{/snippet}

{#snippet rowWords(row: NotGood)}
  <span class="not-good-sign">
    {#if row.warning}{@render warningSign()}{:else}<Mark mark={row.mark} />{/if}
  </span>
  <span class="not-good-label">{row.label}</span>
  {#if row.detail !== ""}
    <span class="not-good-detail">{row.detail}</span>
  {/if}
{/snippet}

<div class="state-chip" data-state-chip>
  {#if chip === null}
    <span class="state-good">
      <Mark mark="checked" word="all good" />
      <span class="state-good-words" aria-hidden="true">all good</span>
    </span>
  {:else}
    <Popover bind:open>
      {#snippet trigger()}
        {#if chip.sign === "warning"}
          {@render warningSign()}
        {:else}
          <Mark mark={chip.sign} />
        {/if}
        <span class="state-count" class:state-fault={fault}>
          {chip.words}
        </span>
      {/snippet}
      <div class="not-good-list" data-panel="not-good">
        <h3 class="not-good-title">{chip.words}</h3>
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
  /* the sign of a warning: the sign of the band, in the colour of a mark that waits */
  .warning-sign {
    display: inline-flex;
    justify-content: center;
    width: 14px;
    color: var(--mark-busy);
    line-height: 1;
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
