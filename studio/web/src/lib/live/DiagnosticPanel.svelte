<script lang="ts">
  // The panel of one status of the section LIVE (design 8.3 of the live desk: "a diagnostics
  // row opens a panel"), for the key `live.diagnostics.<name>`. At the top, the mark of its row
  // (the server gives it) and its level. Then `Status`: the message, the hardware id, the sim
  // stamp of the message and the wall age; then `Values`: each key and value as the node gives
  // them.
  //
  // The wall age: protocol 6 has no field for it (12.4). The page shows the time since this
  // status last changed as the page got it, on the clock of the page (`LiveState.changedAt`);
  // the tap sends a status again only when it changed, not at each repeat. It is a display
  // only: no state comes from it. A status that is not there now (the server drops the
  // statuses at a new epoch, and each comes again at its next repeat) says so.
  import Mark from "#lib/blocks/Mark.svelte";
  import type { Row, TreeNode } from "#lib/link/protocol.ts";
  import PanelGroup from "#lib/panels/PanelGroup.svelte";
  import type { PanelState } from "#lib/panels/panel_state.svelte.ts";
  import { firstNode } from "#lib/panels/tree.ts";
  import ValueRows from "#lib/panels/ValueRows.svelte";
  import type { LiveState } from "./state.svelte.ts";

  type Props = {
    /** The name of the status (`hs_plant: timing`). */
    name: string;
    live: LiveState;
    /** The tree with the rows of LIVE: the row of the status gives the mark. */
    tree: readonly TreeNode[];
    groupState: PanelState;
    /** The page clock, ms (a test gives its own). */
    clock?: () => number;
  };
  let {
    name,
    live,
    tree,
    groupState,
    clock = () => Date.now(),
  }: Props = $props();

  /** The tick of the wall age, ms (no source: the age is in whole seconds). */
  const TICK_MS = 1000;

  const status = $derived(live.status(name));
  const row = $derived(
    firstNode(tree, (n) => n.thing === `live.diagnostics.${name}`),
  );
  /** The page time of now, ms: it moves each `TICK_MS` while the panel shows. */
  let now = $state(0);
  $effect(() => {
    const tick = () => (now = clock());
    tick();
    const timer = setInterval(tick, TICK_MS);
    return () => clearInterval(timer);
  });
  const rows = $derived.by((): Row[] => {
    if (status === null) return [];
    const at = live.changedAt(name);
    const age = at === null ? null : Math.max(0, Math.round((now - at) / 1000));
    return [
      { label: "message", text: status.message },
      { label: "hardware id", text: status.hardware_id },
      { label: "sim stamp", text: `${status.stamp_s.toFixed(3)} s` },
      ...(age === null ? [] : [{ label: "wall age", text: `${age} s` }]),
    ];
  });
  const values = $derived(
    (status?.values ?? []).map(({ key, value }) => ({
      label: key,
      text: value,
    })),
  );
  const isSmall = (id: string) => groupState.isSmall("diagnostic", id);
  const setSmall = (id: string, small: boolean) =>
    groupState.setSmall("diagnostic", id, small);
</script>

{#if status === null}
  <p class="live-wait">no status of this name now</p>
{:else}
  <p class="live-state" data-level={status.level}>
    <!-- the word beside it says the level: a screen reader reads it one time -->
    <span class="live-mark" aria-hidden="true">
      <Mark mark={row?.mark ?? null} word={status.level} />
    </span>
    <span class="live-word">{status.level}</span>
  </p>
  <PanelGroup
    id="status"
    title="Status"
    bind:small={() => isSmall("status"), (on) => setSmall("status", on)}
  >
    <ValueRows {rows} />
  </PanelGroup>
  {#if values.length > 0}
    <PanelGroup
      id="values"
      title="Values"
      count={values.length}
      bind:small={() => isSmall("values"), (on) => setSmall("values", on)}
    >
      <ValueRows rows={values} />
    </PanelGroup>
  {/if}
{/if}

<style>
  .live-state {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 4px 0 8px;
  }
  .live-mark {
    display: inline-flex;
  }
  .live-word {
    font-weight: 500;
  }
  .live-wait {
    margin: 4px 0;
    color: var(--panel-muted);
  }
</style>
