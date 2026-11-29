<script lang="ts">
  // The style sheet of each route (the page and the gallery): the tokens, the fonts, the kit.
  import "#lib/theme.css";

  let { children } = $props();
</script>

{@render children()}
