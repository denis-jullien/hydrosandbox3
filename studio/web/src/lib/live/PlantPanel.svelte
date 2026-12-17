<script lang="ts">
  // The Plant panel (design 8.3 of the live desk): the content of the panel card for the row
  // Plant of the section LIVE (the key `live.plant`). At the top, the state of the link to the
  // plant: the mark of the row Plant (the server gives it), the state word and the note of the
  // tap. Below it, `Values`: the rows that the tap makes (run file, mode, step, controller
  // period, epoch, step count, sim time, position NED, body velocity, body rates, roll and
  // pitch, each joint and flap angle, each propeller speed, lost records, the craft match and its
  // reason), text with units: the page computes no number. With no run (no tap, no plant) there
  // are no rows: the state line says why.
  import Mark from "#lib/blocks/Mark.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import PanelGroup from "#lib/panels/PanelGroup.svelte";
  import type { PanelState } from "#lib/panels/panel_state.svelte.ts";
  import { firstNode } from "#lib/panels/tree.ts";
  import ValueRows from "#lib/panels/ValueRows.svelte";
  import type { LiveState } from "./state.svelte.ts";

  type Props = {
    live: LiveState;
    /** The tree with the rows of LIVE: the row Plant gives the mark. */
    tree: readonly TreeNode[];
    groupState: PanelState;
  };
  let { live, tree, groupState }: Props = $props();

  const row = $derived(firstNode(tree, (n) => n.thing === "live.plant"));
  const state = $derived(live.state);
  const note = $derived(live.link?.note ?? null);
  /** The rows of the run of a known plant: with no tap or no plant the held run is of an
   *  earlier link. */
  const rows = $derived(
    state === "no tap" || state === "no plant" ? [] : (live.run?.rows ?? []),
  );
</script>

<p class="live-state" data-live-state={state}>
  <!-- the words beside it say the state: a screen reader reads them one time -->
  <span class="live-mark" aria-hidden="true">
    <Mark mark={row?.mark ?? null} word={state} />
  </span>
  <span class="live-word">{state}</span>
  {#if note !== null && note !== ""}
    <span class="live-note">· {note}</span>
  {/if}
</p>

{#if rows.length > 0}
  <PanelGroup
    id="values"
    title="Values"
    count={rows.length}
    bind:small={
      () => groupState.isSmall("plant", "values"),
      (on) => groupState.setSmall("plant", "values", on)
    }
  >
    <ValueRows {rows} />
  </PanelGroup>
{/if}

<style>
  .live-state {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    column-gap: 8px;
    margin: 4px 0 8px;
  }
  .live-mark {
    display: inline-flex;
  }
  .live-word {
    font-weight: 500;
  }
  .live-note {
    color: var(--panel-muted);
    overflow-wrap: anywhere;
  }
</style>
