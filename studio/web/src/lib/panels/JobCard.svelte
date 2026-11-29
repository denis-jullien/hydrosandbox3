<script lang="ts">
  // The job status card at the foot of the left side (design 6 of the page redesign). Small
  // (it is small at the start), it shows its title and one line: how many jobs it has and how
  // many of them run. Open, it lists each job of the session with its name, its state as a
  // mark and a word, and a button that stops it while it waits or runs. A job that is done or
  // stopped leaves the list 5 s after its end; a failed job stays until its button Clear
  // (jobs.ts), and the line of the small card counts it.
  import { untrack } from "svelte";
  import Button from "#lib/blocks/Button.svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import {
    ENDED,
    type JobMessage,
    type JobState,
    type Mark as MarkName,
  } from "#lib/link/protocol.ts";
  import { JobEnds, jobKey } from "./jobs.ts";

  type Props = {
    jobs: JobMessage[];
    onstop: (job: number) => void;
    small?: boolean;
    /** The height of the card, CSS pixels: the page fits the first view again when it
     *  changes. */
    height?: number;
  };
  let {
    jobs,
    onstop,
    small = $bindable(true),
    height = $bindable(0),
  }: Props = $props();

  /** The mark of each state; the word of the state is beside it. */
  const MARK: Record<JobState, MarkName> = {
    waiting: "busy",
    running: "busy",
    done: "checked",
    failed: "fault",
    stopped: "unchecked",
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

  // a timer for the next job that leaves the list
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
  /** The line of the small card: `2 jobs, 1 runs`, with the failed jobs when there are some. */
  const line = $derived.by(() => {
    if (shown.length === 0) return "no job";
    const runs = shown.filter((job) => job.state === "running").length;
    const failed = shown.filter((job) => job.state === "failed").length;
    const count = `${shown.length} job${shown.length === 1 ? "" : "s"}`;
    return `${count}, ${runs} runs${failed > 0 ? `, ${failed} failed` : ""}`;
  });

  function clear(job: JobMessage) {
    ends.clear(job);
    now = performance.now();
  }
</script>

<div class="job-card" data-panel="jobs" bind:offsetHeight={height}>
  <Card title="Job status" kind={line} bind:small>
    {#if shown.length === 0}
      <p class="job-none">No job waits or runs.</p>
    {:else}
      <ul aria-label="jobs">
        {#each shown as job (jobKey(job))}
          <li class="job-row" data-job data-state={job.state}>
            <!-- the word beside the mark says the state: a screen reader does not say it
                 two times -->
            <span class="job-mark" aria-hidden="true">
              <Mark mark={MARK[job.state]} word={job.state} />
            </span>
            <span class="job-name">{job.name}</span>
            <span class="job-state">
              {job.state}{#if job.message}: {job.message}{/if}
            </span>
            <span class="job-act">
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
            </span>
          </li>
        {/each}
      </ul>
    {/if}
  </Card>
</div>

<style>
  /* The card is not higher than this box: its body scrolls. It has the width of the column
     that it is in (the width of the tree card): a long job name does not make it wider. */
  .job-card {
    flex: none;
    display: flex;
    flex-direction: column;
    box-sizing: border-box;
    width: 0;
    min-width: 100%;
    min-height: 0;
    max-height: 40%;
  }
  ul {
    margin: 0 0 -4px;
    padding: 0;
    list-style: none;
  }
  /* a job: its mark, its name and its button on one line, its state below the name */
  .job-row {
    display: grid;
    grid-template-columns: 14px minmax(0, 1fr) auto;
    column-gap: 8px;
    padding: 4px 0;
  }
  .job-row + .job-row {
    border-top: 1px solid var(--hover-background);
  }
  .job-mark {
    display: inline-flex;
    align-self: start;
    margin-top: 3px; /* at the middle of the first line of the name */
  }
  /* a name is a short sentence: it takes a second line, it is not cut */
  .job-name {
    overflow-wrap: anywhere;
  }
  .job-state {
    grid-column: 2;
    grid-row: 2;
    color: var(--panel-muted);
    overflow-wrap: anywhere;
  }
  .job-row[data-state="failed"] .job-state {
    color: var(--fault-text);
  }
  .job-act {
    grid-column: 3;
    grid-row: 1 / span 2;
    align-self: start;
  }
  .job-none {
    margin: 0;
    color: var(--panel-muted);
  }
</style>
