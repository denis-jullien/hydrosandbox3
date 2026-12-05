<script lang="ts">
  // A name of the server (a job, a check): it breaks only at a space or after `_` (a break
  // chance after each `_`), not inside a word. Its text is the name, whole.
  let { text }: { text: string } = $props();
  const pieces = $derived(text.split("_"));
</script>

{#each pieces as piece, k (k)}{#if k > 0}_<wbr />{/if}{piece}{/each}
