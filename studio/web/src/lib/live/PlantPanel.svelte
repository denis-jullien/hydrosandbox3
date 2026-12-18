<script lang="ts">
  // The Plant panel (design 8.3 of the live desk): the content of the panel card for the row
  // Plant of the section LIVE (the key `live.plant`). At the top, the state of the link to the
  // plant: the mark of the row Plant (the server gives it), the state word and the note of the
  // tap. Below it, `Values`: the rows that the tap makes (run file, mode, step, controller
  // period, epoch, step count, sim time, position NED, body velocity, body rates, roll and
  // pitch, each joint and flap angle, each propeller speed, lost records, the craft match and its
  // reason), text with units: the page computes no number. With no run (no tap, no plant) there
  // are no rows: the words of design 6.4 ("What the person sees") say how to start the tap or
  // the plant, with the commands as text to copy (the page runs nothing), and the note of the
  // tap (its start with the log, a failed check, its end) shows on a line below them.
  import Mark from "#lib/blocks/Mark.svelte";
  import type { TreeNode } from "#lib/link/protocol.ts";
  import PanelGroup from "#lib/panels/PanelGroup.svelte";
  import type { PanelState } from "#lib/panels/panel_state.svelte.ts";
  import { firstNode } from "#lib/panels/tree.ts";
  import ValueRows from "#lib/panels/ValueRows.svelte";
  import type { LiveState } from "./state.svelte.ts";
  import { setupOf } from "./words.ts";

  type Props = {
    live: LiveState;
    /** The tree with the rows of LIVE: the row Plant gives the mark. */
    tree: readonly TreeNode[];
    groupState: PanelState;
  };
  let { live, tree, groupState }: Props = $props();

  const row = $derived(firstNode(tree, (n) => n.thing === "live.plant"));
  const state = $derived(live.state);
  const note = $derived(
    live.link?.note === undefined || live.link.note === ""
      ? null
      : live.link.note,
  );
  /** The words of 6.4 for a state with no plant linked, or null. */
  const setup = $derived(setupOf(state));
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
  {#if setup === null && note !== null}
    <span class="live-note" data-live-note>· {note}</span>
  {/if}
</p>

{#if setup !== null}
  <p class="live-setup" data-setup-text>{setup.text}</p>
  {#each setup.commands as command (command)}
    <pre class="live-command" data-command><code>{command}</code></pre>
  {/each}
  {#if note !== null}
    <p class="live-note live-note-line" data-live-note>{note}</p>
  {/if}
{/if}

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
  .live-setup {
    margin: 0 0 6px;
  }
  /* a command to copy: the text of the numbers, a thin border, the lines wrap */
  .live-command {
    margin: 0 0 6px;
    padding: 4px 6px;
    border: 1px solid var(--panel-border);
    border-radius: 4px;
    font-family: var(--font-mono);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    user-select: text;
  }
  .live-note-line {
    margin: 2px 0 8px;
  }
</style>
