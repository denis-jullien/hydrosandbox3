<script lang="ts">
  // A row of options of which one is chosen, on the toggle group of the kit (each option is
  // a radio). The chosen option has the chosen ground, the accent text and a bar at its foot:
  // the colour is not the only signal. A click on the chosen option changes nothing.
  import * as ToggleGroup from "#lib/kit/toggle-group/index.ts";

  type Props = {
    /** The accessible name of the row. */
    ariaLabel: string;
    options: { value: string; label: string }[];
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
    <ToggleGroup.Item value={option.value}>{option.label}</ToggleGroup.Item>
  {/each}
</ToggleGroup.Root>
