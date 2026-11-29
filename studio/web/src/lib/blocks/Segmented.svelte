<script lang="ts">
  // A row of options of which one is chosen, on SvSegmented of @svgrid/grid. The chosen option
  // has the sign ✓ before its label: the colour is not the only signal.
  import { SvSegmented } from "@svgrid/grid";

  type Props = {
    /** The accessible name of the row. */
    ariaLabel: string;
    options: { value: string; label: string }[];
    value: string;
    onchange: (value: string) => void;
  };
  let { ariaLabel, options, value, onchange }: Props = $props();

  let shown = $derived(
    options.map((o) => ({
      value: o.value,
      label: o.value === value ? `✓ ${o.label}` : o.label,
    })),
  );
</script>

<SvSegmented
  {ariaLabel}
  options={shown}
  {value}
  onChange={(v) => onchange(String(v))}
/>
