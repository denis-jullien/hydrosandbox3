<script lang="ts">
  // The strip at the foot: each job of the session with its name, its state as a sign and a
  // word, and a button that stops it while it waits or runs. A job that is done or stopped
  // leaves the strip 5 s after its end; a failed job stays until its button Clear (jobs.ts).
  import { untrack } from "svelte";
  import Button from "#lib/blocks/Button.svelte";
  import { ENDED, type JobMessage, type JobState } from "#lib/link/protocol.ts";
  import { JobEnds, jobKey } from "./jobs.ts";

  type Props = {
    jobs: JobMessage[];
    onstop: (job: number) => void;
    /** The height of the strip, CSS pixels (0 when it does not show). */
    height?: number;
  };
  let { jobs, onstop, height = $bindable(0) }: Props = $props();

  const SIGN: Record<JobState, string> = {
    waiting: "◷",
    running: "▶",
    done: "✓",
    failed: "✗",
    stopped: "◼",
  };

  const ends = new JobEnds();
  /** A new value shows the jobs again (a job left, a job was cleared). */
  let now = $state(performance.now());

  $effect(() => {
    const list = jobs;
    untrack(() => {
      if (ends.see(list, performance.now())) now = performance.now();
    });
  });

  // a timer for the next job that leaves the strip
  $effect(() => {
    const next = ends.nextLeave(jobs, now);
    if (next === null) return;
    const timer = setTimeout(
      () => (now = performance.now()),
      Math.max(0, next - now) + 20,
    );
    return () => clearTimeout(timer);
  });

  const shown = $derived(ends.shown(jobs, now));

  function clear(job: JobMessage) {
    ends.clear(job);
    now = performance.now();
  }

  $effect(() => {
    if (shown.length === 0) height = 0;
  });
</script>

{#if shown.length > 0}
  <section
    class="strip"
    aria-label="jobs"
    data-covers
    bind:offsetHeight={height}
  >
    <ul>
      {#each shown as job (jobKey(job))}
        <li class="job" data-state={job.state}>
          <span class="sign" aria-hidden="true">{SIGN[job.state]}</span>
          <span class="name">{job.name}</span>
          <span class="state">{job.state}</span>
          {#if job.message}<span class="message">{job.message}</span>{/if}
          {#if !ENDED.includes(job.state)}
            <Button
              label="Stop"
              ariaLabel={`Stop: ${job.name}`}
              onclick={() => onstop(job.id)}
            />
          {:else if job.state === "failed"}
            <Button
              label="Clear"
              ariaLabel={`Clear: ${job.name}`}
              onclick={() => clear(job)}
            />
          {/if}
        </li>
      {/each}
    </ul>
  </section>
{/if}

<style>
  .strip {
    /* at the foot, in the middle of the strip between the panels: the layers are at the
       left, the text and the axes at the right */
    position: fixed;
    left: calc((var(--free-left, 0px) + 100vw - var(--free-right, 0px)) / 2);
    transform: translateX(-50%);
    bottom: var(--gap);
    max-width: max(
      240px,
      calc(
        100vw - var(--free-left, 0px) - var(--free-right, 0px) - 2 * var(--gap)
      )
    );
    max-height: 30vh;
    overflow: auto;
    padding: 6px 10px;
    border-radius: 10px;
    background: var(--panel-background);
    color: var(--panel-text);
    box-shadow: var(--panel-shadow);
    font-size: var(--font-size-small);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .job {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: 28px;
  }
  .sign {
    width: 1em;
    font-weight: 700;
  }
  .state {
    color: var(--panel-muted);
  }
  .job[data-state="failed"] .state,
  .job[data-state="failed"] .message {
    color: var(--fault-text);
  }
  .message {
    color: var(--panel-muted);
  }
</style>
