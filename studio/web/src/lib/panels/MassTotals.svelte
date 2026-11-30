<script lang="ts">
  // The result block of the mass (design 13.3 of the page redesign): the total mass, the total
  // centre of gravity, the inertia about it (its three rows), then one row for each principal
  // axis: its radius of gyration and its direction. The numbers are those of the `scene`
  // message (mass.ts): the page computes none. With no totals (no scene: the craft does not
  // build, or it waits for its cut), one line says that the totals need a craft that builds.
  // The card of the group Mass, of the body and of a point mass show it.
  // Body axes: +x forward, +y starboard, +z down, metres. The totals are at zero joint angles.
  // Two equal principal values: the axes in their plane are not unique. An axis is "axis 1, 2
  // or 3" and nothing else. The row of an axis has the sign of its ring in the view
  // (view/gyration.ts): the same colour and the same dash, so a person matches a ring with its
  // row. The word "axis 1" goes with the sign: the colour is not the only signal.
  import type { Vector3 } from "#lib/link/protocol.ts";
  import {
    dashArray,
    drawnShare,
    RING_SIGNS,
    type Dash,
  } from "#lib/view/gyration.ts";
  import {
    inertiaScale,
    inertiaText,
    massText,
    metresText,
    type LedgerTotal,
  } from "./mass.ts";

  type Props = { total: LedgerTotal | null };
  let { total }: Props = $props();

  const AXES = ["x", "y", "z"] as const;
  /** The length of the sign of a ring in the card, px. The dash with the fewest periods shows
   *  one period in it; the others have the same scale. */
  const SIGN_PX = 22;
  const FEWEST = Math.min(
    ...RING_SIGNS.filter((s) => drawnShare(s.dash) < 1).map(
      (s) => s.dash.periods,
    ),
  );
  const signDash = (dash: Dash) =>
    dashArray(dash, (SIGN_PX * FEWEST) / dash.periods);

  /** The full value of a number for its hover text. */
  const full = (value: number | null | undefined) =>
    value === null || value === undefined ? undefined : String(value);
  /** The three values of a row, or three empty values. */
  const three = (row: Vector3 | null | undefined): (number | null)[] =>
    row ?? [null, null, null];
  /** The scale of the inertia, for the format of its terms. */
  const scale = $derived(inertiaScale(total?.inertia_cg_kgm2));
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
    <colgroup>
      <col />
      <col class="total-radius" />
      {#each AXES as axis (axis)}<col class="total-axis" />{/each}
    </colgroup>
    <thead>
      <tr>
        <td colspan="2"></td>
        {#each AXES as axis (axis)}<th scope="col">{axis}</th>{/each}
      </tr>
    </thead>
    <tbody>
      <tr data-total="mass">
        <th scope="row" colspan="2">total mass</th>
        <td class="total-number" colspan="3" title={full(total.mass_kg)}>
          {massText(total.mass_kg)}
        </td>
      </tr>
      <tr data-total="cg">
        <th scope="row" colspan="2">centre of gravity (m)</th>
        {@render numbers(three(total.cg_m), metresText)}
      </tr>
      <tr class="total-part">
        <th scope="rowgroup" colspan="5">inertia about it (kg m2)</th>
      </tr>
      {#each AXES as axis, k (axis)}
        <tr data-total={`inertia.${k}`}>
          <th scope="row" colspan="2" class="total-sub">row {axis}</th>
          {@render numbers(three(total.inertia_cg_kgm2?.[k]), (v) =>
            inertiaText(v, scale),
          )}
        </tr>
      {/each}
      <tr class="total-part">
        <th scope="rowgroup" colspan="5">
          principal axes
          <span class="total-heads">radius of gyration (m), direction</span>
        </th>
      </tr>
      {#each RING_SIGNS as sign, k (k)}
        <tr data-total={`axis.${k}`}>
          <th scope="row" class="total-sub">
            <span class="axis-name">
              <svg
                class="axis-sign"
                data-sign={k + 1}
                width={SIGN_PX}
                height="8"
                viewBox={`0 0 ${SIGN_PX} 8`}
                aria-hidden="true"
              >
                <line
                  x1="0"
                  y1="4"
                  x2={SIGN_PX}
                  y2="4"
                  stroke={`var(${sign.token})`}
                  stroke-dasharray={signDash(sign.dash)}
                />
              </svg>
              axis {k + 1}
            </span>
          </th>
          <td
            class="total-number total-key"
            data-total={`gyration.${k}`}
            title={full(total.gyration_m?.[k])}
          >
            {metresText(total.gyration_m?.[k])}
          </td>
          {@render numbers(three(total.axes?.[k]), metresText)}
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
  /* fixed columns: the radius and x, y, z have the width of their digits, the names have the
     rest. So x, y and z line up in each row, and a name does not wrap. */
  .total-grid {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  .total-axis {
    width: 62px;
  }
  .total-radius {
    width: 54px;
  }
  .total-grid th,
  .total-grid td {
    padding: 3px 2px;
    font-weight: 400;
    vertical-align: baseline;
    white-space: nowrap;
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
  /* the names of the columns of the rows of the axes, in words, after the title */
  .total-grid .total-heads {
    margin-left: 4px;
    font-weight: 400;
    color: var(--panel-muted);
  }
  .total-grid .total-sub {
    padding-left: 8px;
  }
  .axis-name {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .axis-sign {
    flex: none;
    fill: none;
    stroke-width: 2;
  }
  /* the radius of gyration is the number of the ring: a little heavier than its direction */
  .total-grid .total-key {
    font-weight: 500;
  }
  /* mono digits, right-aligned: the columns line up */
  .total-number {
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
    text-align: end;
    white-space: nowrap;
  }
</style>
