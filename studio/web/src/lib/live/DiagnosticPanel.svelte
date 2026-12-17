<script lang="ts">
  // The panel of one status of the section LIVE (design 8.3 of the live desk: "a diagnostics
  // row opens a panel"), for the key `live.diagnostics.<name>`. At the top, the mark of its row
  // (the server gives it) and its level. Then `Status`: the message, the hardware id and the
  // sim time of the message (`stamp_s`, design 12.4); then `Values`: each key and value as the
  // node gives them. Design 8.3 also asks for the wall age of a status: protocol 6 has no field
  // for it, so the panel does not show it (an open point). A status that is not there now (the
  // server drops the statuses at a new epoch, and each comes again at its next repeat) says so.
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
  };
  let { name, live, tree, groupState }: Props = $props();

  const status = $derived(live.status(name));
  const row = $derived(
    firstNode(tree, (n) => n.thing === `live.diagnostics.${name}`),
  );
  const rows = $derived.by((): Row[] =>
    status === null
      ? []
      : [
          { label: "message", text: status.message },
          { label: "hardware id", text: status.hardware_id },
          {
            label: "sim time of the message",
            text: `${status.stamp_s.toFixed(3)} s`,
          },
        ],
  );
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
