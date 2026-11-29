<script lang="ts">
  // A line of text with its label, on SvTextInput of @svgrid/grid. The label of SvField is
  // 12.5 px: this block shows a label of its own at the size of the page (13 px or more).
  import { SvTextInput } from "@svgrid/grid";

  type Props = {
    label: string;
    value: string;
    placeholder?: string;
    onchange: (value: string) => void;
  };
  let { label, value, placeholder, onchange }: Props = $props();
  const id = $props.id();
</script>

<div class="text-input">
  <label for={id}>{label}</label>
  <SvTextInput
    {id}
    {value}
    {placeholder}
    type="search"
    clearable
    block
    onChange={onchange}
  />
</div>

<style>
  .text-input {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  label {
    font-size: var(--font-size-small);
    font-weight: 600;
  }
  .text-input :global(.sv-text__input) {
    font-size: var(--font-size);
  }
</style>
