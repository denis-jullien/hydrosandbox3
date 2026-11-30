<script lang="ts">
  // The result block of the mass (design 13.3 of the page redesign): the total mass, the total
  // centre of gravity, the inertia about it (its three rows), then for each principal axis its
  // direction and its radius of gyration. The numbers are those of the `scene` message
  // (mass.ts): the page computes none. With no totals (no scene: the craft does not build, or
  // it waits for its cut), one line says that the totals need a craft that builds. The card of
  // the group Mass, of the body and of a point mass show it.
  // Body axes: +x forward, +y starboard, +z down, metres. The totals are at zero joint angles.
  // Two equal principal values: the axes in their plane are not unique. Each axis shows its
  // direction and its radius only.
  import type { Vector3 } from "#lib/link/protocol.ts";
  import {
    inertiaText,
    massText,
    metresText,
    type LedgerTotal,
  } from "./mass.ts";

  type Props = { total: LedgerTotal | null };
  let { total }: Props = $props();

  const AXES = ["x", "y", "z"] as const;
  /** The full value of a number for its hover text. */
  const full = (value: number | null | undefined) =>
    value === null || value === undefined ? undefined : String(value);
  /** The three values of a row, or three empty values. */
  const three = (row: Vector3 | null | undefined): (number | null)[] =>
    row ?? [null, null, null];
</script>

{#snippet numbers(row: (number | null)[], text: (v: number | null) => string)}
  {#each row as value, k (k)}
    <td class="total-number" title={full(value)}>{text(value)}</td>
  {/each}
{/snippet}

{#if total === null}
  <p class="total-wait">The totals need a craft that builds.</p>
{:else}
  <table class="total-grid">
    <thead>
      <tr>
        <td></td>
        {#each AXES as axis (axis)}<th scope="col">{axis}</th>{/each}
      </tr>
    </thead>
    <tbody>
      <tr data-total="mass">
        <th scope="row">total mass</th>
        <td class="total-number" colspan="3" title={full(total.mass_kg)}>
          {massText(total.mass_kg)}
        </td>
      </tr>
      <tr data-total="cg">
        <th scope="row">centre of gravity (m)</th>
        {@render numbers(three(total.cg_m), metresText)}
      </tr>
      <tr class="total-part">
        <th scope="rowgroup" colspan="4">inertia about it (kg m2)</th>
      </tr>
      {#each AXES as axis, k (axis)}
        <tr data-total={`inertia.${k}`}>
          <th scope="row" class="total-sub">row {axis}</th>
          {@render numbers(three(total.inertia_cg_kgm2?.[k]), inertiaText)}
        </tr>
      {/each}
      <tr class="total-part">
        <th scope="rowgroup" colspan="4">principal axes</th>
      </tr>
      {#each [0, 1, 2] as k (k)}
        <tr data-total={`axis.${k}`}>
          <th scope="row" class="total-sub">axis {k + 1}, direction</th>
          {@render numbers(three(total.axes?.[k]), metresText)}
        </tr>
        <tr data-total={`gyration.${k}`}>
          <th scope="row" class="total-sub">radius of gyration</th>
          <td
            class="total-number"
            colspan="3"
            title={full(total.gyration_m?.[k])}
          >
            {metresText(total.gyration_m?.[k])} m
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
{/if}

<style>
  .total-wait {
    margin: 4px 0;
    color: var(--panel-muted);
  }
  .total-grid {
    width: 100%;
    border-collapse: collapse;
  }
  .total-grid th,
  .total-grid td {
    padding: 3px 2px;
    font-weight: 400;
    vertical-align: baseline;
  }
  .total-grid thead th {
    color: var(--panel-muted);
    text-align: end;
  }
  .total-grid tbody th {
    color: var(--panel-muted);
    text-align: start;
  }
  .total-grid tbody tr + tr {
    border-top: 1px solid var(--hover-background);
  }
  .total-grid .total-part th {
    padding-top: 8px;
    font-weight: 600;
    color: var(--panel-text);
  }
  .total-grid .total-sub {
    padding-left: 12px;
  }
  /* mono digits, right-aligned: the columns line up */
  .total-number {
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
    text-align: end;
    white-space: nowrap;
  }
</style>
