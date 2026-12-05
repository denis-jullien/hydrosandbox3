<script lang="ts">
  // The parameters card at the top right of the view (design 8, the sketch): the list of the
  // sets of the params file with the set in use, then a row for each parameter that the craft
  // file asks for (`p.number`): its name, a number field and a slider of 1000 steps of its
  // range. A change goes to the server (`ParamChanges`: one change of each name for each
  // picture that came back); the server writes the params file and gives a new picture. While
  // a change waits, the row shows the value that the person chose; then the value of the file.
  // The number field sends at Enter or when it loses the focus. A refusal of the server shows
  // under the title. The page makes no set and deletes none: the person edits the params file.
  // The rules are in params.ts.
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import Card from "#lib/blocks/Card.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import * as DropdownMenu from "#lib/kit/dropdown-menu/index.ts";
  import { Input } from "#lib/kit/input/index.ts";
  import { Slider } from "#lib/kit/slider/index.ts";
  import type { ParamsMessage } from "#lib/link/protocol.ts";
  import type { ParamChanges } from "#lib/state/params.svelte.ts";
  import {
    NO_SET_IN_USE,
    paramRows,
    rounded,
    rowsOff,
    setChoices,
    valueOf,
    WRITTEN,
    type ParamRow,
  } from "./params.ts";

  type Props = {
    params: ParamsMessage;
    changes: ParamChanges;
    /** The person chose a set (null: the written values). */
    onuse: (set: string | null) => void;
    small?: boolean;
    /** True while the list of the sets is open (a popover). */
    setsOpen?: boolean;
  };
  let {
    params,
    changes,
    onuse,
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

  /** The name of the slider that the person moves now (from a pointer down or a key on it to
   *  the end of the move), or null. The slider puts a value of the server on its steps and gives it as a change: only a
   *  move of the person sends. */
  let moving: string | null = null;

  /** Send the value `value` of the row `row`, rounded to its digits, when it is new. */
  function change(row: ParamRow, value: number): void {
    const next = rounded(value, row.low, row.high);
    if (next !== row.value) changes.change(row.name, next, params.use);
  }

  /** The text of the number field of `row`: its value in the range with the digits of the row
   *  (sent when it is new), or the value shown again when the text is not a number. */
  function commit(row: ParamRow, field: HTMLInputElement): void {
    const value = valueOf(field.value);
    if (value === null) {
      field.value = row.text;
      return;
    }
    const next = rounded(value, row.low, row.high);
    field.value = next.toFixed(row.digits);
    change(row, next);
  }
</script>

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
          {#each choices as choice, k (choice.label)}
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
    {#if rows.length === 0}
      <p class="params-words">the craft file asks for no parameter</p>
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
          value={row.text}
          disabled={row.off}
          onkeydown={(event: KeyboardEvent) => {
            if (event.key === "Enter")
              commit(row, event.currentTarget as HTMLInputElement);
          }}
          onblur={(event: FocusEvent) =>
            commit(row, event.currentTarget as HTMLInputElement)}
        />
        <div
          class="param-slider"
          onpointerdowncapture={() => (moving = row.name)}
          onkeydowncapture={() => (moving = row.name)}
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
            onValueChange={(value: number) => {
              if (moving === row.name) change(row, value);
            }}
            onValueCommit={() => (moving = null)}
          />
        </div>
        <span class="param-range">{row.low}</span>
        <span class="param-range param-high">{row.high}</span>
      </div>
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
    font-size: 11px;
    line-height: 14px;
  }
  .param-high {
    grid-area: high;
    justify-self: end;
  }
</style>
