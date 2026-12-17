<script lang="ts">
  // The foot line (design 6 of the page redesign): one line at the bottom, a solid bar. At the
  // left, the selected thing and its kind. At the right, the state of the link, the state of
  // the plant of the live desk (`plant running`, design 8.3 of the live desk; shell.ts
  // `plantWords`), the back end of the 3-D view and the count of the errors (shell.ts
  // `errorCount`). The line shows the
  // name of the back end only (`WebGL2`); its hover text is the whole line of the page, with
  // the reason. A line that says why there is no view shows whole.
  //
  // When the line has no room: a long name takes the ellipsis (its kind stays), and the hover
  // text of the left side is the whole of it. At the right only the words of
  // the back end are cut (a long reason of a view that did not start): the state of the link
  // and the count of errors stay in the window. The right side takes at most 60 % of the line.
  import type { ErrorMessage } from "#lib/link/protocol.ts";
  import { errorCount } from "./shell.ts";

  type Props = {
    /** The name of the selected thing, group or gate; null when nothing is selected. */
    name: string | null;
    kind: string | null;
    /** The step of the grid (`grid 0.1 m`, view/grid.ts), or null: the grid is off. */
    grid: string | null;
    /** The words of the state of the link. */
    link: string;
    /** The word of the plant (`plant running`), or null: none while the link is lost. */
    plant?: string | null;
    /** True when the plant is faulted or stale: the word has the fault colour. */
    plantFault?: boolean;
    /** The line of the back end of the view (`Back end: WebGL2 (...)`), or why there is none. */
    backend: string;
    /** The error of the band, or null. */
    error: ErrorMessage | null;
  };
  let {
    name,
    kind,
    grid,
    link,
    plant = null,
    plantFault = false,
    backend,
    error,
  }: Props = $props();

  const engine = $derived(/^Back end: (\S+)/.exec(backend)?.[1] ?? backend);
  /** The whole of the left side, for its hover text. */
  const subject = $derived(
    name === null
      ? null
      : [name, kind].filter((word) => word !== null).join(" "),
  );
</script>

<footer class="foot-line" data-area="foot" data-covers>
  <div class="foot-subject" data-subject title={subject ?? undefined}>
    {#if name === null}
      <span class="foot-quiet">nothing selected</span>
    {:else}
      <span class="foot-name">{name}</span>
      {#if kind !== null}<span class="foot-item">{kind}</span>{/if}
    {/if}
  </div>
  <div class="foot-state">
    {#if grid !== null}<span class="foot-item" data-grid>{grid}</span>{/if}
    <span class="foot-item" data-link>{link}</span>
    {#if plant !== null}
      <span class="foot-item" class:foot-fault={plantFault} data-plant>
        {plant}
      </span>
    {/if}
    <span class="foot-item foot-backend" data-backend title={backend}>
      {engine}
    </span>
    <span class="foot-item" class:foot-fault={error !== null} data-errors>
      {#if error !== null}<span aria-hidden="true">✗</span>{/if}
      {errorCount(error)}
    </span>
  </div>
</footer>

<style>
  .foot-line {
    display: flex;
    align-items: center;
    gap: 24px;
    box-sizing: border-box;
    height: var(--foot-height);
    padding: 0 12px 0 16px;
    background: var(--panel-background);
    color: var(--panel-muted);
    border-top: 1px solid var(--panel-border);
    font-size: var(--font-size-small);
    line-height: var(--line-height);
    white-space: nowrap;
    pointer-events: auto;
  }
  .foot-subject,
  .foot-state {
    display: flex;
    align-items: center;
    min-width: 0;
  }
  /* the left side takes the room that the right side leaves */
  .foot-subject {
    flex: 1 1 0;
  }
  .foot-state {
    flex: 0 1 auto;
    max-width: 60%;
  }
  .foot-name {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--panel-text);
    font-weight: 600;
  }
  /* a thin rule between two items of a side; an item is not cut */
  .foot-item {
    flex: none;
    margin-left: 10px;
    padding-left: 10px;
    border-left: 1px solid var(--panel-border);
    line-height: 16px;
  }
  .foot-state .foot-item:first-child {
    margin-left: 0;
    padding-left: 0;
    border-left: none;
  }
  /* but for the words of the back end: a long reason takes the ellipsis */
  .foot-item.foot-backend {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .foot-fault {
    color: var(--fault-text);
    font-weight: 500;
  }
</style>
