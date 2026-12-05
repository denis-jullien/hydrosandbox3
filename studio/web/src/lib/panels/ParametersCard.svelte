<script lang="ts">
  // The parameters card at the top right of the view (design 8, the sketch): the list of the
  // sets of the params file with the set in use, then a row for each parameter that the craft
  // file asks for (`p.number`): its name, a number field and a slider of 1000 steps of its
  // range. A change goes to the server (`ParamChanges`: one change of each name for each
  // picture that came back); the server writes the params file and gives a new picture. While
  // a change waits, the row shows the value that the person chose; then the value of the file.
  // The number field sends at Enter or when it loses the focus, only when the person typed in
  // it, with the set in use that the card showed at the first key; a new params message does
  // not replace the text that the person types (a row that goes off drops it). A typed value
  // outside the range goes to the nearest end of the range: a line under the row says so until
  // the next change of the value or the range of that row. A refusal of the server, and an error of the params file, show
  // under the title. A change that waits more than WAIT_WORDS_MS says what it waits for. The
  // page makes no set and deletes none: the person edits the params file. The rules are in
  // params.ts.
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import { untrack } from "svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import * as DropdownMenu from "#lib/kit/dropdown-menu/index.ts";
  import { Input } from "#lib/kit/input/index.ts";
  import { Slider } from "#lib/kit/slider/index.ts";
  import type { ErrorMessage, ParamsMessage } from "#lib/link/protocol.ts";
  import type { ParamChanges } from "#lib/state/params.svelte.ts";
  import {
    isSliderKey,
    NO_SET_IN_USE,
    noRowsWords,
    onStep,
    outsideWords,
    paramRows,
    rounded,
    rowsOff,
    setChoices,
    valueOf,
    WAIT_WORDS_MS,
    waitWords,
    WRITTEN,
    type Load,
    type ParamRow,
  } from "./params.ts";

  type Props = {
    params: ParamsMessage;
    changes: ParamChanges;
    /** The person chose a set (null: the written values). */
    onuse: (set: string | null) => void;
    /** Whether a picture passed: none on the page yet, the last one failed, or good. */
    load: Load;
    /** The name of the job that runs now, or null. */
    running: string | null;
    /** The error of the band: the card shows it when it is an error of the params file. */
    error: ErrorMessage | null;
    small?: boolean;
    /** True while the list of the sets is open (a popover). */
    setsOpen?: boolean;
  };
  let {
    params,
    changes,
    onuse,
    load,
    running,
    error,
    small = $bindable(false),
    setsOpen = $bindable(false),
  }: Props = $props();

  const rows = $derived(paramRows(params, (name) => changes.chosen(name)));
  const choices = $derived(setChoices(params));
  /** The index of the set in use in `choices`, as the value of the radio group. */
  const chosenIndex = $derived(
    String(choices.findIndex((choice) => choice.set === params.use)),
  );
  /** The params file at the right of the title; a change of a value makes it. */
  const line = $derived(params.exists ? params.file : "no params file yet");
  /** The message of the error of the band when it is an error of the params file. */
  const fileError = $derived(
    error !== null && error.file === params.file ? error.message : null,
  );

  /** The name of the slider that the person moves now, or null: from a pointer down in the
   *  slider or a key of the slider, to a pointer up, the key up of a key of the slider, the
   *  end of the move or a loss of the focus. The slider puts a value of the server on its
   *  steps and gives it as a change: only a move of the person sends. */
  let moving: string | null = null;

  /** The text that the person typed in the number field of each row, until it is sent, with
   *  the set in use that the card showed at the first key (null: the written values). A text
   *  that is again the shown text is no draft: the field then follows the server. */
  let drafts = $state<Record<string, { text: string; set: string | null }>>({});
  /** The words of each row whose last typed value was outside its range (`outsideWords`),
   *  with the value that was used and the range, until the next change of that row. */
  let outside = $state<
    Record<string, { words: string; used: number; low: number; high: number }>
  >({});
  // a row that is off or gone drops its typed text (it cannot be sent later); a row that is
  // off or gone, or whose value or range changed (also from outside: an editor, a set, the
  // craft file), drops its words: they are no longer true
  $effect(() => {
    const on = new Map(
      rows.filter((row) => !row.off).map((row) => [row.name, row]),
    );
    for (const name of untrack(() => Object.keys(drafts)))
      if (!on.has(name)) delete drafts[name];
    for (const [name, kept] of untrack(() => Object.entries(outside))) {
      const row = on.get(name);
      if (
        row === undefined ||
        row.value !== kept.used ||
        row.low !== kept.low ||
        row.high !== kept.high
      )
        delete outside[name];
    }
  });

  /** True when a change waited more than WAIT_WORDS_MS. */
  let late = $state(false);
  $effect(() => {
    if (!changes.waiting) return;
    const timer = setTimeout(() => (late = true), WAIT_WORDS_MS);
    return () => {
      clearTimeout(timer);
      late = false;
    };
  });

  /** Send the value `value` of the row `row`, rounded to its digits, when it is new, for the
   *  set `set` that the card showed. A change of the row removes its words. */
  function change(
    row: ParamRow,
    value: number,
    set: string | null = params.use,
  ): void {
    delete outside[row.name];
    const next = rounded(value, row.low, row.high);
    if (next !== row.value) changes.change(row.name, next, set);
  }

  /** The value `value` of the slider of `row` while the person moves it: sent when it is not
   *  only the value of the row put on a step of the slider. */
  function slid(row: ParamRow, value: number): void {
    if (moving !== row.name) return;
    const next = rounded(value, row.low, row.high);
    if (next !== onStep(row)) change(row, next);
  }

  /** The text that the person typed in the number field of `row`: its value in the range with
   *  the digits of the row (sent when it is new), for the set of the draft. The field then
   *  shows the text of the row again. A field with no typed text, or with the text that it
   *  shows, sends nothing. A value outside the range gives the words of the row, also when
   *  the end of the range is already its value. */
  function commit(row: ParamRow): void {
    const draft = drafts[row.name];
    if (draft === undefined) return;
    delete drafts[row.name];
    if (draft.text === row.text) return;
    const value = valueOf(draft.text);
    if (value === null) return;
    change(row, value, draft.set);
    const words = outsideWords(row, value);
    if (words !== null)
      outside[row.name] = {
        words,
        used: rounded(value, row.low, row.high),
        low: row.low,
        high: row.high,
      };
  }

  /** The person typed: the field of `row` shows `text`. The draft keeps the set of its first
   *  key; a text that is the shown text drops the draft. */
  function typed(row: ParamRow, text: string): void {
    if (text === row.text) {
      delete drafts[row.name];
      return;
    }
    const set = row.name in drafts ? drafts[row.name].set : params.use;
    drafts[row.name] = { text, set };
  }

  /** A pointer down in the slider itself (not in the space around it), with the main button,
   *  starts a move of the person. */
  function pressed(row: ParamRow, event: PointerEvent): void {
    const place = event.currentTarget as HTMLElement;
    const slider = place.querySelector('[data-slot="slider"]');
    if (event.button === 0 && slider?.contains(event.target as Node))
      moving = row.name;
  }
</script>

<svelte:window
  onpointerup={() => (moving = null)}
  onpointercancel={() => (moving = null)}
/>

<div class="params-card" data-panel="params">
  <Card title="Parameters" bind:small {line}>
    <DropdownMenu.Root bind:open={setsOpen}>
      <DropdownMenu.Trigger class="set-button" data-params-sets>
        <span class="set-label">set:</span>
        <span class="set-name">{params.use ?? WRITTEN}</span>
        <ChevronDownIcon />
      </DropdownMenu.Trigger>
      <DropdownMenu.Content align="start" class="w-56">
        <DropdownMenu.RadioGroup
          value={chosenIndex}
          onValueChange={(index) => {
            const choice = choices[Number(index)];
            if (choice !== undefined && choice.set !== params.use)
              onuse(choice.set);
          }}
        >
          {#each choices as choice, k (k)}
            <DropdownMenu.RadioItem value={String(k)} closeOnSelect>
              {choice.label}
            </DropdownMenu.RadioItem>
          {/each}
        </DropdownMenu.RadioGroup>
      </DropdownMenu.Content>
    </DropdownMenu.Root>
    {#if params.refused !== null}
      <p class="params-words" data-params-refused role="status">
        <span class="sign" aria-hidden="true"><Mark mark="fault" /></span>
        {params.refused}
      </p>
    {:else if rowsOff(params)}
      <p class="params-words" role="status">{NO_SET_IN_USE}</p>
    {/if}
    {#if fileError !== null}
      <p class="params-words" data-params-error role="status">
        <span class="sign" aria-hidden="true"><Mark mark="fault" /></span>
        {fileError}
      </p>
    {/if}
    {#if late && changes.waiting}
      <p class="params-words" data-params-wait role="status">
        {waitWords(running)}
      </p>
    {/if}
    {#if rows.length === 0}
      <p class="params-words" data-params-none>{noRowsWords(load)}</p>
    {/if}
    {#each rows as row (row.name)}
      <div class="param" data-param={row.name}>
        <label class="param-name" for={`param-${row.name}`} title={row.name}>
          {row.name}
        </label>
        <Input
          id={`param-${row.name}`}
          class="param-number"
          inputmode="decimal"
          autocomplete="off"
          bind:value={
            () => drafts[row.name]?.text ?? row.text,
            (text: string) => typed(row, text)
          }
          disabled={row.off}
          onkeydown={(event: KeyboardEvent) => {
            if (event.key === "Enter") commit(row);
          }}
          onblur={() => commit(row)}
        />
        <div
          class="param-slider"
          onpointerdowncapture={(event: PointerEvent) => pressed(row, event)}
          onkeydowncapture={(event: KeyboardEvent) => {
            if (isSliderKey(event.key)) moving = row.name;
          }}
          onkeyupcapture={(event: KeyboardEvent) => {
            if (isSliderKey(event.key)) moving = null;
          }}
          onfocusout={() => (moving = null)}
        >
          <Slider
            type="single"
            min={row.low}
            max={row.high}
            step={row.step}
            value={row.value}
            disabled={row.off}
            aria-label={`${row.name}, from ${row.low} to ${row.high}`}
            onValueChange={(value: number) => slid(row, value)}
            onValueCommit={() => (moving = null)}
          />
        </div>
        <span class="param-range">{row.low}</span>
        <span class="param-range param-high">{row.high}</span>
      </div>
      {#if outside[row.name] !== undefined}
        <p class="params-words" data-params-outside={row.name} role="status">
          {outside[row.name].words}
        </p>
      {/if}
    {/each}
  </Card>
</div>

<style>
  .params-card {
    display: flex;
    flex-direction: column;
    min-height: 0;
    width: var(--params-width);
  }
  :global(.set-button) {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    max-width: 100%;
    height: var(--control-height);
    padding: 0 6px;
    border: 1px solid var(--control-border);
    border-radius: var(--control-radius);
    cursor: pointer;
  }
  :global(.set-button:hover) {
    background: var(--hover-background);
  }
  :global(.set-button:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }
  :global(.set-button svg) {
    flex: none;
    width: 14px;
    height: 14px;
    color: var(--panel-muted);
  }
  .set-label {
    color: var(--panel-muted);
  }
  .set-name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .params-words {
    display: flex;
    gap: 6px;
    margin: 6px 0 0;
    color: var(--panel-muted);
  }
  .sign {
    flex: none;
    display: inline-flex;
    padding-top: 2px;
  }
  /* the name and the number on one line, the slider under them with the ends of the range */
  .param {
    display: grid;
    grid-template-columns: 1fr 1fr;
    grid-template-areas:
      "name number"
      "slider slider"
      "low high";
    align-items: center;
    column-gap: 8px;
    margin-top: 10px;
  }
  .param-name {
    grid-area: name;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .param :global(.param-number) {
    grid-area: number;
    justify-self: end;
    width: 96px;
    text-align: end;
    font-variant-numeric: tabular-nums;
  }
  .param-slider {
    grid-area: slider;
    display: flex;
    align-items: center;
    height: 20px;
    padding: 0 6px;
  }
  .param-range {
    grid-area: low;
    color: var(--panel-muted);
    font-size: var(--font-size-small);
    /* a line lower than the line of the theme: the card keeps its height, so the Fit of the
       first view does not change */
    line-height: 14px;
  }
  .param-high {
    grid-area: high;
    justify-self: end;
  }
</style>
