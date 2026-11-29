<script lang="ts">
  // The strip at the foot: each job of the session with its name, its state as a sign and a
  // word, and a button that stops it while it waits or runs.
  import Button from "#lib/blocks/Button.svelte";
  import { ENDED, type JobMessage, type JobState } from "#lib/link/protocol.ts";

  type Props = { jobs: JobMessage[]; onstop: (job: number) => void };
  let { jobs, onstop }: Props = $props();

  const SIGN: Record<JobState, string> = {
    waiting: "○",
    running: "◐",
    done: "✓",
    failed: "✗",
    stopped: "■",
  };
</script>

{#if jobs.length > 0}
  <section class="strip" aria-label="jobs" data-covers>
    <ul>
      {#each jobs as job (job.id)}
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
