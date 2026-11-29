<script lang="ts">
  // The list of Quick find (design 9 of the page redesign): a dialog with a text input and
  // the items that hold the typed text, on the command list of the kit. The arrow keys move
  // in the list, Enter runs the item, Escape closes the dialog. An item has a label and,
  // at its right, a hint (its kind, its key).
  import * as Command from "#lib/kit/command/index.ts";

  type Item = { id: string; label: string; hint: string | null };
  type Props = {
    open?: boolean;
    items: Item[];
    onrun: (id: string) => void;
    placeholder: string;
  };
  let { open = $bindable(false), items, onrun, placeholder }: Props = $props();

  function run(id: string) {
    open = false;
    onrun(id);
  }

  /** The rank of an item for the typed text: 1 when its label starts with the text, 0.5 when
   *  its label or its hint holds it, 0 (not shown) when it does not. The kit ranks by letters
   *  in order with other letters between them: `rud` then finds `front_strut_stbd`. */
  function rank(_id: string, typed: string, words?: string[]): number {
    const text = typed.trim().toLowerCase();
    const [label = "", hint = ""] = (words ?? []).map((w) => w.toLowerCase());
    if (label.startsWith(text)) return 1;
    return label.includes(text) || hint.includes(text) ? 0.5 : 0;
  }
</script>

<Command.Dialog
  bind:open
  title={placeholder}
  description={placeholder}
  filter={rank}
>
  <Command.Input {placeholder} />
  <Command.List>
    <Command.Empty>No item has this text.</Command.Empty>
    {#each items as item (item.id)}
      <!-- the id is the value: two items can have the same label -->
      <Command.Item
        value={item.id}
        keywords={[item.label, item.hint ?? ""]}
        onSelect={() => run(item.id)}
      >
        <span class="label">{item.label}</span>
        {#if item.hint !== null}
          <Command.Shortcut class="pl-3 tracking-normal whitespace-nowrap">
            {item.hint}
          </Command.Shortcut>
        {/if}
      </Command.Item>
    {/each}
  </Command.List>
</Command.Dialog>

<style>
  .label {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
