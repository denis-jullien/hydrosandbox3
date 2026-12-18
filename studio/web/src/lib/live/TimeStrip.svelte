<script lang="ts">
  // The time strip of the live desk (design 8.3, 8.4): at the foot centre, above the foot line,
  // the commands of the plant and the time. The commands are only here (not in the ribbon). A
  // button shows in the states of design 8.2 and only when the tap sees its service
  // (time_strip.ts `buttonsOf`). Step N has its count in its label; the button beside it opens
  // the choices: 1 step, one controller period, 200 steps, or a typed count from 1 to 2000.
  // One command at a time (command.svelte.ts): while it is pending the buttons are disabled and
  // a line says what waits; its reply (or its failure, in the words of the server) shows for
  // 3 s. The time, the epoch and the measured real-time factor are those of the tap. No
  // shortcut key. Each command has a slot of its own at a fixed place (the final review, P1):
  // Pause, Resume, Step N with its choices, then Reset apart; the time and the line of the
  // result come after them, so no button moves under the pointer when the state changes or
  // when the line comes or goes.
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import Mark from "#lib/blocks/Mark.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import type { LiveAction } from "#lib/link/protocol.ts";
  import { Button, buttonVariants } from "#lib/kit/button/index.ts";
  import { Input } from "#lib/kit/input/index.ts";
  import type { Command } from "./command.svelte.ts";
  import type { LiveState } from "./state.svelte.ts";
  import {
    MOST_STEPS,
    buttonsOf,
    periodSteps,
    stepChoices,
    stepsOf,
    stripShown,
    timeWords,
  } from "./time_strip.ts";

  type Props = {
    live: LiveState;
    command: Command;
    /** True while the link to the server is lost. */
    lost: boolean;
  };
  let { live, command, lost }: Props = $props();

  /** The classes of a hidden copy of a button label: the same box as a button of the strip. */
  const GHOST = buttonVariants({ variant: "outline" });
  /** The classes of a hidden copy of the button of the step choices. */
  const GHOST_ICON = buttonVariants({ variant: "ghost", size: "icon" });

  const shown = $derived(stripShown(live.state, command.state, lost));
  /** No button while the link to the server is lost: no command can go. */
  const buttons = $derived(buttonsOf(lost ? "no tap" : live.state, live.run));
  const period = $derived(periodSteps(live.run));
  const choices = $derived(stepChoices(live.run));
  /** The count that the person chose, or null: one controller period (else 1 step). */
  let chosen = $state<number | null>(null);
  const steps = $derived(chosen ?? period ?? 1);
  const words = $derived(timeWords(live.pose?.message ?? null, live.state));
  const pending = $derived(command.state === "pending");

  let choicesOpen = $state(false);
  /** The text of the typed count. */
  let typed = $state("");
  const typedSteps = $derived(stepsOf(typed));
  const typedWrong = $derived(typed.trim() !== "" && typedSteps === null);

  function choose(count: number) {
    chosen = count;
    choicesOpen = false;
  }

  function useTyped() {
    if (typedSteps !== null) choose(typedSteps);
  }

  /** The words of a choice: the count, and what it is. */
  function choiceWords(count: number): string {
    const unit = count === 1 ? "step" : "steps";
    return count === period && count !== 1
      ? `${count} ${unit}: one controller period`
      : `${count} ${unit}`;
  }

  /** The name of the command `action` in the line of the strip. */
  function actionWord(action: LiveAction | null, count: number | null): string {
    switch (action) {
      case "reset":
        return "Reset";
      case "pause":
        return "Pause";
      case "resume":
        return "Resume";
      case "step":
        return `Step ${count ?? ""}`.trim();
      default:
        return "Command";
    }
  }

  const line = $derived(
    command.state === "idle"
      ? null
      : `${actionWord(command.action, command.steps)}: ${
          command.state === "pending"
            ? "waits for the reply"
            : command.message || (command.state === "done" ? "done" : "failed")
        }`,
  );
</script>

{#if shown}
  <div
    class="time-strip"
    data-time-strip
    data-covers
    role="group"
    aria-label="Commands of the plant"
  >
    <!-- one slot for each command, always in this order and always there: a button that does
         not show in a state leaves its slot empty. A hidden copy of the longest label of the
         slot (aria-hidden) gives the slot its width, so no button moves -->
    <span class="slot" data-strip-slot="pause">
      <span class={GHOST} aria-hidden="true">Pause</span>
      {#if buttons.pause}
        <Button
          variant="outline"
          data-command="pause"
          disabled={pending}
          title="Pause the plant"
          onclick={() => command.send("pause")}
        >
          Pause
        </Button>
      {/if}
    </span>
    <span class="slot" data-strip-slot="resume">
      <span class={GHOST} aria-hidden="true">Resume</span>
      {#if buttons.resume}
        <Button
          variant="outline"
          data-command="resume"
          disabled={pending}
          title="Resume the plant"
          onclick={() => command.send("resume")}
        >
          Resume
        </Button>
      {/if}
    </span>
    <span class="slot" data-strip-slot="step">
      <span class="step" aria-hidden="true">
        <span class={GHOST}>Step {MOST_STEPS}</span>
        <span class={GHOST_ICON}></span>
      </span>
      {#if buttons.step}
        <span class="step">
          <Button
            variant="outline"
            data-command="step"
            disabled={pending}
            title={`Make ${steps} ${steps === 1 ? "step" : "steps"} of the plant`}
            onclick={() => command.send("step", steps)}
          >
            Step {steps}
          </Button>
          <Popover label="Step count" quiet bind:open={choicesOpen}>
            {#snippet trigger()}<ChevronDownIcon />{/snippet}
            <div class="choices">
              {#each choices as count (count)}
                <button
                  type="button"
                  class="choice"
                  data-step-choice
                  aria-pressed={count === steps}
                  onclick={() => choose(count)}
                >
                  {choiceWords(count)}
                </button>
              {/each}
              <label class="typed">
                <span>Steps, from 1 to {MOST_STEPS}</span>
                <Input
                  aria-label={`Steps, from 1 to ${MOST_STEPS}`}
                  aria-invalid={typedWrong}
                  inputmode="numeric"
                  autocomplete="off"
                  placeholder={String(steps)}
                  bind:value={typed}
                  onkeydown={(event: KeyboardEvent) => {
                    if (event.key === "Enter") useTyped();
                  }}
                />
              </label>
              {#if typedWrong}
                <p class="typed-error" data-steps-error role="status">
                  Type a whole number from 1 to {MOST_STEPS}.
                </p>
              {/if}
              <Button
                variant="outline"
                disabled={typedSteps === null}
                onclick={useTyped}
              >
                Use the typed count
              </Button>
            </div>
          </Popover>
        </span>
      {/if}
    </span>
    <!-- Reset apart from the others: it drops the run and the plots with one click -->
    <span class="slot reset" data-strip-slot="reset">
      <span class={GHOST} aria-hidden="true">Reset</span>
      {#if buttons.reset}
        <Button
          variant="outline"
          data-command="reset"
          disabled={pending}
          title="Reset the plant: epoch + 1, time 0"
          onclick={() => command.send("reset")}
        >
          Reset
        </Button>
      {/if}
    </span>
    <span class="time" data-strip-slot="time">
      {#if words !== null}
        <span class="time-words" data-time>
          <span>{words.time}</span>
          <span>{words.epoch}</span>
          {#if words.realtime !== null}<span>{words.realtime}</span>{/if}
        </span>
      {/if}
    </span>
    <!-- always there, so that a screen reader hears each new line; the rest of the width -->
    <span class="status" data-strip-slot="status" role="status">
      {#if line !== null}
        <span
          class="command-line"
          data-command-line
          data-failed={command.state === "failed" ? "" : undefined}
          title={line}
        >
          {#if command.state === "failed"}<Mark
              mark="fault"
              word="failed"
            />{/if}
          {line}
        </span>
      {/if}
    </span>
  </div>
{/if}

<style>
  /* a grid of fixed slots across the width of the dock, from its left edge (design 8.3 puts the
     strip at the foot centre; with the width of the dock no slot moves when the time words or
     the line of a result change) */
  .time-strip {
    display: grid;
    grid-template-columns: repeat(4, max-content) max-content minmax(0, 1fr);
    align-items: center;
    column-gap: 6px;
    align-self: stretch;
    box-sizing: border-box;
    min-height: calc(var(--control-height) + 12px);
    padding: 6px 8px;
    background: var(--panel-background);
    color: var(--panel-text);
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
    box-shadow: var(--card-shadow);
    font-size: var(--font-size);
    line-height: var(--line-height);
    pointer-events: auto;
  }
  /* the hidden copy and the button are in the same cell: the cell has the width of the copy */
  .slot {
    display: grid;
    align-items: center;
  }
  .slot > :global(*) {
    grid-area: 1 / 1;
  }
  .slot > :global(button) {
    width: 100%;
  }
  .slot > [aria-hidden="true"] {
    visibility: hidden;
  }
  .reset {
    margin-left: 6px;
    padding-left: 12px;
    border-left: 1px solid var(--panel-border);
  }
  .step {
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }
  .step > :global(button[data-command]) {
    flex: 1;
  }
  .time {
    margin-left: 6px;
  }
  .time-words {
    display: inline-flex;
    gap: 10px;
    font-family: var(--font-numbers);
    font-variant-numeric: tabular-nums;
    color: var(--panel-muted);
    white-space: nowrap;
  }
  .status {
    min-width: 0;
  }
  .command-line {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .command-line[data-failed] {
    color: var(--fault-text);
  }
  .choices {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .choice {
    height: var(--row-height);
    padding: 0 8px;
    border-radius: var(--control-radius);
    text-align: start;
    cursor: pointer;
  }
  .choice:hover {
    background: var(--hover-background);
  }
  .choice[aria-pressed="true"] {
    background: var(--chosen-background);
    color: var(--accent);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .choice:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .typed {
    display: flex;
    flex-direction: column;
    gap: 2px;
    margin-top: 6px;
    color: var(--panel-muted);
  }
  .typed-error {
    margin: 0;
    color: var(--fault-text);
  }
</style>
