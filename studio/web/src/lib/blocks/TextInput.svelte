<script lang="ts">
  // A line of text to find or to filter, on the input of the kit. The label is the name of
  // the input for a screen reader; it is not drawn (a row of a card is for content). The
  // placeholder says what to type. The input has the clear button of a search input.
  import SearchIcon from "@lucide/svelte/icons/search";
  import { Input } from "#lib/kit/input/index.ts";

  type Props = {
    label: string;
    value: string;
    placeholder?: string;
    onchange: (value: string) => void;
  };
  let { label, value, placeholder, onchange }: Props = $props();
</script>

<div class="text-input">
  <span class="sign" aria-hidden="true"><SearchIcon /></span>
  <Input
    type="search"
    class="pl-6"
    aria-label={label}
    {placeholder}
    bind:value={() => value, (next) => onchange(String(next ?? ""))}
  />
</div>

<style>
  .text-input {
    position: relative;
    display: flex;
    align-items: center;
  }
  .sign {
    position: absolute;
    left: 6px;
    display: inline-flex;
    color: var(--panel-muted);
    pointer-events: none;
  }
  .sign :global(svg) {
    width: 14px;
    height: 14px;
  }
</style>
