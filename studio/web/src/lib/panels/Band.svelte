<script lang="ts">
  // The band at the top of the view: each state that a person must see, with a sign and words
  // (no link to the server, a refusal, a link that waits for its craft, an old picture, a
  // craft that does not build or that waits for its cut). The line of the back end of the 3-D
  // view is at the foot, at the right, under the axes marker and the text panel.
  import type { BandLine } from "#lib/link/session.svelte.ts";

  type Props = {
    lines: BandLine[];
    backend: string;
    /** False: the line of the back end is hidden with the panels (F9); the band stays. */
    showBackend?: boolean;
  };
  let { lines, backend, showBackend = true }: Props = $props();

  // the line says why there is no view: it is a fault
  let failed = $derived(!backend.startsWith("Back end:"));
</script>

{#if lines.length > 0}
  <div class="band" role="status" data-covers>
    {#each lines as line (line.text)}
      <p class="line">
        <span class="sign" aria-hidden="true">{line.sign}</span>
        <span class="words">{line.text}</span>
      </p>
    {/each}
  </div>
{/if}

{#if showBackend || failed}
  <p class="backend" class:failed data-covers>
    {#if failed}<span class="sign" aria-hidden="true">✗</span>{/if}
    <span class="words">{backend}</span>
  </p>
{/if}

<style>
  .band {
    position: fixed;
    /* below the bar of the view, at the centre of the strip between the panels */
    top: calc(2 * var(--gap) + var(--view-bar-height));
    left: calc((var(--free-left, 0px) + 100vw - var(--free-right, 0px)) / 2);
    transform: translateX(-50%);
    max-width: calc(
      100vw - var(--free-left, 0px) - var(--free-right, 0px) - 2 * var(--gap)
    );
    padding: 6px 12px;
    border: 2px solid var(--band-border);
    border-radius: 8px;
    background: var(--band-background);
    color: var(--band-text);
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size);
  }
  .line {
    margin: 0;
    display: flex;
    gap: 8px;
  }
  .line + .line {
    margin-top: 4px;
  }
  .sign {
    font-weight: 700;
  }
  .backend {
    position: fixed;
    right: var(--gap);
    bottom: var(--gap);
    margin: 0;
    padding: 4px 8px;
    border-radius: 6px;
    background: var(--panel-background);
    color: var(--panel-text);
    font-size: var(--font-size-small);
  }
  .backend.failed {
    border: 2px solid var(--band-border);
    background: var(--band-background);
    color: var(--band-text);
  }
</style>
