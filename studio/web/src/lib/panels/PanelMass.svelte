<script lang="ts">
  // The card of the group Mass (design 13.3 of the page redesign): the ledger (mass.ts). The
  // group `Items` has one row for the body and one for each point mass, with its mass, its
  // place and its frame. A row is a link to its thing, and its name for a screen reader says
  // each number with its label (the heads of the columns are for the eye). The group `Totals
  // of the craft` has the result block (MassTotals.svelte), then a note: when the ledger has a
  // point mass, that a point mass has no inertia of its own; then what the total is. With no
  // scene the rows have no number, and the result block says that the totals need a craft
  // that builds. The page computes no number: each comes from the `scene` message.
  //
  // In a piece tab (`ontotals` is not null) the ledger has the point masses of the piece, with
  // their numbers in the axes of the piece (mass.ts `ledgerOf` of the scene of the piece), and
  // no totals: one line says that the totals are in the craft tab, as a link (design 6.2 of
  // the piece tabs).
  import Icon from "#lib/blocks/Icon.svelte";
  import { GROUP } from "#lib/link/protocol.ts";
  import {
    hasPointMass,
    massText,
    metresText,
    NO_NUMBER,
    POINT_MASS_NOTE,
    rowName,
    type Ledger,
  } from "./mass.ts";
  import MassTotals from "./MassTotals.svelte";
  import PanelGroup from "./PanelGroup.svelte";
  import type { PanelState } from "./panel_state.svelte.ts";

  type Props = {
    /** The ledger of the group (mass.ts `ledgerOf` of the scene of the tab). */
    ledger: Ledger;
    groupState: PanelState;
    /** Select the row `id` of the tree. */
    onrow: (id: string) => void;
    /** In a piece tab: go to the totals of the craft in the craft tab; null in the craft
     *  tab. */
    ontotals?: (() => void) | null;
  };
  let { ledger, groupState, onrow, ontotals = null }: Props = $props();

  const pointNote = $derived(hasPointMass(ledger));

  /** A place as `x, y, z` with 4 decimals; `–` with no place. */
  const placeText = (at: readonly number[] | null) =>
    at === null ? NO_NUMBER : at.map((v) => metresText(v)).join(", ");

  /** The small state of the group `id`, kept for the group Mass. */
  const isSmall = (id: string) => groupState.isSmall(GROUP.mass, id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall(GROUP.mass, id, small);
</script>

<PanelGroup
  id="items"
  title="Items"
  count={ledger.items.length}
  bind:small={() => isSmall("items"), (on) => setSmall("items", on)}
>
  <ul class="ledger-rows">
    <li class="ledger-head" aria-hidden="true">
      <span></span>
      <span>item</span>
      <span>mass</span>
      <span>place x, y, z (m)</span>
      <span>frame</span>
    </li>
    {#each ledger.items as item (item.thing)}
      <!-- each item comes from a row of the tree: it has a row to select -->
      <li>
        <button
          type="button"
          class="ledger-row"
          data-row={item.label}
          aria-label={rowName(item)}
          title={`Select ${item.label}`}
          onclick={() => item.id !== null && onrow(item.id)}
        >
          <span class="ledger-icon"><Icon name={item.kind} /></span>
          <span class="ledger-name">{item.label}</span>
          <span class="ledger-mass" title={item.mass_kg?.toString()}>
            {massText(item.mass_kg)}
          </span>
          <span class="ledger-place" title={item.at_m?.join(", ")}>
            {placeText(item.at_m)}
          </span>
          <span class="ledger-frame" title={item.frame ?? undefined}>
            {item.frame ?? NO_NUMBER}
          </span>
        </button>
      </li>
    {/each}
  </ul>
</PanelGroup>

{#if ontotals !== null}
  <p class="ledger-note">
    <button
      type="button"
      class="ledger-link"
      data-totals
      onclick={() => ontotals()}
    >
      The totals of the craft are in the craft tab.
    </button>
  </p>
{:else}
  <PanelGroup
    id="totals"
    title="Totals of the craft"
    bind:small={() => isSmall("totals"), (on) => setSmall("totals", on)}
  >
    <MassTotals total={ledger.total} />
    {#if pointNote || ledger.total !== null}
      <p class="ledger-note">
        {#if pointNote}{POINT_MASS_NOTE}{/if}
        {#if ledger.total !== null}
          The total is the body plus the point masses. If the mass of the body
          is the mass of the whole craft, take each item out of it.
        {/if}
      </p>
    {/if}
  </PanelGroup>
{/if}

<style>
  /* one grid for all rows (each row is a subgrid): the columns line up. A row has two lines:
     the name and the mass, then the place and the frame. */
  .ledger-rows {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr) auto;
    column-gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .ledger-rows > li,
  .ledger-row {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: subgrid;
    align-items: baseline;
  }
  .ledger-rows > li + li {
    border-top: 1px solid var(--hover-background);
  }
  .ledger-head {
    padding: 0 2px 2px;
    color: var(--panel-muted);
  }
  .ledger-row {
    padding: 4px 2px;
    border-radius: var(--control-radius);
    text-align: start;
    cursor: pointer;
  }
  .ledger-row:hover {
    background: var(--hover-background);
  }
  .ledger-row:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .ledger-icon {
    display: inline-flex;
    align-self: center;
    color: var(--panel-muted);
  }
  .ledger-name,
  .ledger-frame {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ledger-row .ledger-name {
    color: var(--accent);
  }
  /* the place and the frame: the second line, below the name and the mass */
  .ledger-head > :nth-child(4),
  .ledger-place {
    grid-column: 2;
  }
  .ledger-mass,
  .ledger-place,
  .ledger-frame {
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .ledger-mass,
  .ledger-frame,
  .ledger-head > :nth-child(3),
  .ledger-head > :nth-child(5) {
    text-align: end;
  }
  .ledger-place,
  .ledger-frame {
    color: var(--panel-muted);
  }
  .ledger-place {
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .ledger-note {
    margin: 8px 0 0;
    color: var(--panel-muted);
  }
  .ledger-link {
    color: var(--accent);
    text-align: start;
    cursor: pointer;
  }
  .ledger-link:hover {
    text-decoration: underline;
  }
  .ledger-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
    border-radius: 2px;
  }
</style>
