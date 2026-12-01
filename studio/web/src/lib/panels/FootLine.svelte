<script lang="ts">
  // The foot line (design 6 of the page redesign): one line at the bottom, a solid bar. At the
  // left, the selected thing, its kind and its place in the text; in a piece tab, beside the
  // place, `piece <use>, as written`; a tab that closed because its piece went, one time (a
  // status: a screen reader says it). At the right, the state of
  // the link, the back end of the 3-D view and the count of the errors of the text. The line
  // shows the name of the back end only (`WebGL2`); its hover text is the whole line of the
  // page, with the reason. A line that says why there is no view shows whole.
  //
  // When the line has no room: a long name takes the ellipsis (its kind and its place stay),
  // and the hover text of the left side is the whole of it. At the right only the words of
  // the back end are cut (a long reason of a view that did not start): the state of the link
  // and the count of errors stay in the window. The right side takes at most 60 % of the line.
  type Props = {
    /** The name of the selected thing, group or gate; null when nothing is selected. */
    name: string | null;
    kind: string | null;
    /** The place of the thing in the text, as `aft.yaml:31`. */
    place: string | null;
    /** The words of a piece tab (`piece aft, as written`), or null in the craft tab. */
    piece?: string | null;
    /** The words of the tabs that closed (`the piece 'aft' is no longer in the craft`), or
     *  null. */
    notice?: string | null;
    /** The step of the grid (`grid 0.1 m`, view/grid.ts), or null: the grid is off. */
    grid: string | null;
    /** The words of the state of the link. */
    link: string;
    /** The line of the back end of the view (`Back end: WebGL2 (...)`), or why there is none. */
    backend: string;
    /** The count of the errors of the text. */
    errors: number;
  };
  let {
    name,
    kind,
    place,
    piece = null,
    notice = null,
    grid,
    link,
    backend,
    errors,
  }: Props = $props();

  const engine = $derived(/^Back end: (\S+)/.exec(backend)?.[1] ?? backend);
  /** The whole of the left side, for its hover text. */
  const subject = $derived(
    name === null
      ? null
      : [name, kind, place].filter((word) => word !== null).join(" "),
  );
</script>

<footer class="foot-line" data-area="foot" data-covers>
  <div class="foot-subject" data-subject title={subject ?? undefined}>
    {#if name === null}
      <span class="foot-quiet">nothing selected</span>
    {:else}
      <span class="foot-name">{name}</span>
      {#if kind !== null}<span class="foot-item">{kind}</span>{/if}
      {#if place !== null}
        <span class="foot-item foot-place">{place}</span>
      {/if}
    {/if}
    {#if piece !== null}
      <span class="foot-item" data-piece>{piece}</span>
    {/if}
    <span class="foot-notice" role="status">
      {#if notice !== null}
        <span class="foot-item" data-notice>{notice}</span>
      {/if}
    </span>
  </div>
  <div class="foot-state">
    {#if grid !== null}<span class="foot-item" data-grid>{grid}</span>{/if}
    <span class="foot-item" data-link>{link}</span>
    <span class="foot-item foot-backend" data-backend title={backend}>
      {engine}
    </span>
    <span class="foot-item" class:foot-fault={errors > 0} data-errors>
      {#if errors > 0}<span aria-hidden="true">✗</span>{/if}
      {errors} text error{errors === 1 ? "" : "s"}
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
  .foot-notice {
    display: contents;
  }
  [data-notice] {
    color: var(--panel-text);
    font-weight: 500;
  }
  .foot-place {
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
  }
  .foot-fault {
    color: var(--fault-text);
    font-weight: 500;
  }
</style>
