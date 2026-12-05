<script lang="ts">
  // A row of options of which one is chosen, on the toggle group of the kit (each option is
  // a radio). The chosen option has the chosen ground, the accent text and a bar at its foot:
  // the colour is not the only signal. A click on the chosen option changes nothing.
  // An option can have short words (`short`). The page shows them in place of the label where
  // a rule of the page hides `.segment-long` and shows `.segment-short`. The label stays the
  // accessible name and the hover text of the option.
  import * as ToggleGroup from "#lib/kit/toggle-group/index.ts";

  type Props = {
    /** The accessible name of the row. */
    ariaLabel: string;
    options: { value: string; label: string; short?: string }[];
    value: string;
    onchange: (value: string) => void;
  };
  let { ariaLabel, options, value, onchange }: Props = $props();
</script>

<ToggleGroup.Root
  type="single"
  variant="outline"
  aria-label={ariaLabel}
  bind:value={
    () => value,
    (next) => {
      // the group gives "" for a click on the chosen option: one option stays chosen
      if (next !== "" && next !== value) onchange(next);
    }
  }
>
  {#each options as option (option.value)}
    {#if option.short === undefined}
      <ToggleGroup.Item value={option.value}>{option.label}</ToggleGroup.Item>
    {:else}
      <ToggleGroup.Item
        value={option.value}
        aria-label={option.label}
        title={option.label}
      >
        <span class="segment-long">{option.label}</span>
        <span class="segment-short" aria-hidden="true">{option.short}</span>
      </ToggleGroup.Item>
    {/if}
  {/each}
</ToggleGroup.Root>

<style>
  .segment-short {
    display: none;
  }
</style>
