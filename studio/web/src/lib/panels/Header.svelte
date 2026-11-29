<script lang="ts">
  // The header of the page (design 6 of the page redesign): one line, a solid bar at the top.
  // The name of the craft; the crumb, which is the path of the selection in the tree (each
  // step that can be selected is a link); the lines of a state that a person must see (no
  // link, an old picture, a craft that does not build), in the fault colour with a sign; the
  // state chip and Quick find, which later tasks give as snippets. The header stays when F9
  // hides the cards.
  import type { Snippet } from "svelte";
  import type { BandLine } from "#lib/link/session.svelte.ts";

  type Props = {
    /** The name of the craft. */
    title: string;
    /** The path of the selection: the section first, the selected row last. A step with the
     *  id "" cannot be selected (a section, a piece): it is not a link. */
    crumb: { id: string; label: string }[];
    oncrumb: (id: string) => void;
    lines: BandLine[];
    chip?: Snippet;
    find?: Snippet;
  };
  let { title, crumb, oncrumb, lines, chip, find }: Props = $props();
</script>

<header class="header-bar" data-area="header" data-covers>
  <h1 class="craft-name" {title}>{title}</h1>
  {#if crumb.length > 0}
    <nav class="crumb" aria-label="Path of the selection">
      <ol>
        {#each crumb as step, k (k)}
          <li data-crumb>
            {#if k === crumb.length - 1}
              <span
                class="crumb-here"
                aria-current="location"
                title={step.label}
              >
                {step.label}
              </span>
            {:else if step.id === ""}
              <span class="crumb-step">{step.label}</span>
            {:else}
              <button
                type="button"
                class="crumb-link"
                title={`Select ${step.label}`}
                onclick={() => oncrumb(step.id)}
              >
                {step.label}
              </button>
            {/if}
          </li>
        {/each}
      </ol>
    </nav>
  {/if}
  <span class="header-room"></span>
  {#if lines.length > 0}
    <div class="header-lines" role="status">
      {#each lines as line (line.text)}
        <p class="header-line" title={line.text}>
          <span class="line-sign" aria-hidden="true">{line.sign}</span>
          <span class="line-words">{line.text}</span>
        </p>
      {/each}
    </div>
  {/if}
  {@render chip?.()}
  {@render find?.()}
</header>

<style>
  .header-bar {
    display: flex;
    align-items: center;
    gap: 16px;
    box-sizing: border-box;
    height: var(--header-height);
    padding: 0 12px 0 16px;
    background: var(--panel-background);
    color: var(--panel-text);
    border-bottom: 1px solid var(--panel-border);
    font-size: var(--font-size);
    line-height: var(--line-height);
    white-space: nowrap;
    pointer-events: auto;
  }
  .craft-name {
    flex: 0 1 auto;
    min-width: 0;
    max-width: 30%;
    margin: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: var(--font-size-title);
    line-height: 22px;
    font-weight: 600;
  }
  .crumb {
    flex: 0 2 auto;
    min-width: 0;
    overflow: hidden;
  }
  ol {
    display: flex;
    align-items: center;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    flex: none;
    color: var(--panel-muted);
  }
  /* the last step is the selected row: it is cut first when the header has no room */
  li:last-child {
    flex: 0 1 auto;
    min-width: 0;
  }
  li + li::before {
    content: "›";
    margin: 0 6px;
    color: var(--panel-muted);
  }
  .crumb-link {
    padding: 2px 4px;
    margin: 0 -4px;
    border-radius: var(--control-radius);
    color: var(--panel-muted);
    cursor: pointer;
  }
  .crumb-link:hover {
    background: var(--hover-background);
    color: var(--panel-text);
  }
  .crumb-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .crumb-here {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--panel-text);
    font-weight: 600;
  }
  .header-room {
    flex: 1 1 0;
  }
  .header-lines {
    flex: 0 1 auto;
    display: flex;
    align-items: center;
    gap: 16px;
    min-width: 0;
  }
  /* a state that a person must see: the fault colour, and a sign (not a colour only) */
  .header-line {
    display: flex;
    gap: 6px;
    min-width: 0;
    margin: 0;
    color: var(--fault-text);
    font-weight: 500;
  }
  .line-sign {
    flex: none;
    font-weight: 700;
  }
  .line-words {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
