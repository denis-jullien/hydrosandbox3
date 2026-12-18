<script lang="ts">
  // The Plant panel (design 8.3 of the live desk): the content of the panel card for the row
  // Plant of the section LIVE (the key `live.plant`). At the top, the state of the link to the
  // plant: the mark of the row Plant (the server gives it), the state word and the note of the
  // tap. Below it, `Values`: the rows that the tap makes (run file, mode, step, controller
  // period, epoch, step count, sim time, position NED, body velocity, body rates, roll and
  // pitch, each joint and flap angle, each propeller speed, lost records, the craft match and its
  // reason), text with units: the page computes no number. With no run (no tap, no plant) there
  // are no rows: the note of `live_link` (the start of the tap with its log, a failed check, its
  // end) comes first, then the words of design 6.4 ("What the person sees") where its case has
  // them, with the commands as text to copy (the page runs nothing; words.ts gives the cases).
  // Under the state: the angles outside their travel (`live_pose.outside`; no design text),
  // and, while the link to the server is lost (`lost`), the word "no link" of the foot line
  // beside the state: the state is the last one that came, not a fact of now.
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
    /** True while the link to the server is lost. */
    lost?: boolean;
  };
  let { live, tree, groupState, lost = false }: Props = $props();

  const row = $derived(firstNode(tree, (n) => n.thing === "live.plant"));
  const state = $derived(live.state);
  const note = $derived(
    live.link?.note === undefined || live.link.note === ""
      ? null
      : live.link.note,
  );
  /** The note and the words of 6.4 for a state with no plant linked, or null. */
  const setup = $derived(setupOf(state, note));
  /** The rows of the run of a known plant: with no tap or no plant the held run is of an
   *  earlier link. */
  const rows = $derived(
    state === "no tap" || state === "no plant" ? [] : (live.run?.rows ?? []),
  );
  /** The angle signals of the newest pose outside their travel, for a known plant. */
  const outside = $derived(
    setup === null ? (live.pose?.message.outside ?? []) : [],
  );
</script>

<p class="live-state" data-live-state={state}>
  <!-- the words beside it say the state: a screen reader reads them one time -->
  <span class="live-mark" aria-hidden="true">
    <Mark mark={row?.mark ?? null} word={state} />
  </span>
  <span class="live-word">{state}</span>
  {#if lost}
    <span class="live-lost" data-live-lost title="no link to the server">
      · no link
    </span>
  {/if}
  {#if setup === null && note !== null}
    <span class="live-note" data-live-note>· {note}</span>
  {/if}
</p>

{#if outside.length > 0}
  <p class="live-outside" data-live-outside>
    outside travel: {outside.join(", ")}
  </p>
{/if}

{#if setup !== null}
  {#if setup.note !== null}
    <p class="live-setup live-setup-note" data-live-note>{setup.note}</p>
  {/if}
  {#if setup.text !== null}
    <p class="live-setup" data-setup-text>{setup.text}</p>
  {/if}
  {#each setup.commands as command (command)}
    <pre class="live-command" data-setup-command><code>{command}</code></pre>
  {/each}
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
  .live-lost,
  .live-outside {
    color: var(--fault-text);
  }
  .live-outside {
    margin: 0 0 8px;
    overflow-wrap: anywhere;
  }
  .live-setup {
    margin: 0 0 6px;
  }
  /* the note of the server: the text colour, the text can be copied */
  .live-setup-note {
    overflow-wrap: anywhere;
    user-select: text;
  }
  /* a command to copy: the text of the numbers, a thin border, the lines wrap */
  .live-command {
    margin: 0 0 6px;
    padding: 4px 6px;
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
    font-family: var(--font-mono);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    user-select: text;
  }
</style>
