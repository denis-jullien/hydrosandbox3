<script lang="ts">
  // The header of the page (design 6 of the page redesign): one line, a solid bar at the top.
  // The name of the craft, or the tabs of the page while the tab of a source file is open
  // (TabStrip.svelte, a snippet of the shell; the name of the craft is then a heading that only
  // a screen reader reads); the crumb, which is the path of the selection in the tree (each
  // step that can be selected is a link; each step has a hover text with its whole label; in
  // a header with no room the steps before the last take the ellipsis first, so that the
  // selected step stays readable); the lines of the band, a state that a person must see (no
  // link, an error of the craft file), in the fault colour with a sign; the state
  // chip (StateChip.svelte) and Quick find, which the shell gives as snippets. In a narrow
  // header the crumb gets shorter before the name of the craft is cut, and a long line takes
  // the ellipsis (its hover text has the whole line); the chip and Quick find stay whole. The
  // crumb is never narrower than the least widths of its steps (`least`): with no more to
  // give, the name of the craft gives its room. The header stays when F9 hides the cards.
  import type { Snippet } from "svelte";
  import type { BandLine } from "./shell.ts";

  type Props = {
    /** The name of the craft. */
    title: string;
    /** The path of the selection: the section first, the selected row last. A step with the
     *  id "" cannot be selected (a section): it is not a link. */
    crumb: { id: string; label: string }[];
    oncrumb: (id: string) => void;
    lines: BandLine[];
    /** The tabs of the page, in the place of the name of the craft. */
    strip?: Snippet;
    chip?: Snippet;
    find?: Snippet;
  };
  let { title, crumb, oncrumb, lines, strip, chip, find }: Props = $props();

  /** A step with a label of at most this count of characters is never cut (`Craft`,
   *  `Foils`): to cut it gives no room worth its loss. */
  const SHORT = 8;

  let steps = $state<HTMLOListElement | null>(null);
  /** The least width of the crumb, px: the sum of the least widths of its steps (a short
   *  step: its width; another step: the least width of its style). The style cannot give
   *  this sum: the least width of words on one line is their whole width. */
  let least = $state(0);

  function measure() {
    if (steps === null) return;
    let sum = 0;
    for (const step of steps.children)
      sum += step.classList.contains("crumb-short")
        ? step.getBoundingClientRect().width
        : parseFloat(getComputedStyle(step).minWidth) || 0;
    least = Math.ceil(sum);
  }

  // a change of the steps; the fonts of the page (the width of a short step)
  $effect(() => {
    void crumb.map((step) => step.label).join("\n");
    measure();
  });
  $effect(() => {
    void document.fonts?.ready.then(measure);
  });
</script>

<header class="header-bar" data-area="header" data-covers>
  {#if strip !== undefined}
    <h1 class="heading-hidden">{title}</h1>
    <div class="tabs-place" class:tabs-alone={crumb.length === 0}>
      {@render strip()}
    </div>
  {:else}
    <h1 class="craft-name" class:craft-alone={crumb.length === 0} {title}>
      {title}
    </h1>
  {/if}
  {#if crumb.length > 0}
    <nav
      class="crumb"
      aria-label="Path of the selection"
      style:min-width={`${least}px`}
    >
      <ol bind:this={steps}>
        {#each crumb as step, k (k)}
          <li data-crumb class:crumb-short={step.label.length <= SHORT}>
            {#if k === crumb.length - 1}
              <span
                class="crumb-here"
                aria-current="location"
                title={step.label}
              >
                {step.label}
              </span>
            {:else if step.id === ""}
              <span class="crumb-step" title={step.label}>{step.label}</span>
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
    gap: 12px;
    box-sizing: border-box;
    height: var(--header-height);
    /* 8 px each side, as the cards under it: Quick find ends at the edge of the cards at the
       right */
    padding: 0 var(--gap);
    background: var(--panel-background);
    color: var(--panel-text);
    border-bottom: 1px solid var(--panel-border);
    font-size: var(--font-size);
    line-height: var(--line-height);
    white-space: nowrap;
    pointer-events: auto;
  }
  /* the last item at the left takes the free room: the lines, the chip and Quick find are at
     the right (an auto margin costs no gap, as an empty item does) */
  .craft-name.craft-alone,
  .tabs-place.tabs-alone,
  .crumb {
    margin-right: auto;
  }
  /* out of sight, read by a screen reader */
  .heading-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    margin: -1px;
    padding: 0;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
    border: 0;
  }
  /* the tabs give their width after the crumb: a tab is cut (the strip scrolls) only when the
     crumb has no more to give. The place of the tabs goes over the rule at the foot of the
     header: the active tab has no rule under it (TabStrip.svelte). */
  .tabs-place {
    flex: 0 1 auto;
    min-width: 0;
    align-self: stretch;
    display: flex;
    align-items: flex-end;
    margin-bottom: -1px;
  }
  /* a thin rule between the tabs and the crumb: on the line of the labels; with its margins it
     takes 1 px more than the gap alone */
  .tabs-place:not(.tabs-alone)::after {
    content: "";
    flex: none;
    width: 1px;
    height: var(--line-height);
    margin: 0 -4px 10px 4px;
    background: var(--panel-border);
  }
  /* the name of the craft starts at 16 px (the line of the words of the ribbon and of the foot
     line); it gives its width after the crumb: it is cut only when the crumb has no more to
     give */
  .craft-name {
    flex: 0 1 auto;
    min-width: 0;
    max-width: 30%;
    margin: 0 0 0 8px;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: var(--font-size-title);
    line-height: 22px;
    font-weight: 600;
  }
  /* the least width of the crumb is in its style attribute (`least`): with less room its
     words went over the state chip */
  .crumb {
    flex: 0 1000 auto;
    min-width: 0;
  }
  ol {
    /* the width of the sign between two steps, with its margins */
    --crumb-sign: 18px;
    display: flex;
    align-items: center;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* A step before the last gives its width first when the header has no room, down to a few
     letters and an ellipsis. Its shrink factor is a million times that of the last step: the
     part that the last step gives is then less than a layout unit (with a factor of 1000 it
     was 0.7 px, and that cut two letters of the selected name). A short step is not cut. The
     least width of a step is the least width of its words (4em) and the sign before it: a
     narrower step put its words over the next step. */
  li {
    display: flex;
    align-items: center;
    flex: 0 1000000 auto;
    min-width: calc(4em + var(--crumb-sign));
    color: var(--panel-muted);
  }
  li:first-child {
    min-width: 4em;
  }
  /* the last step is the selected row: it is cut only when the steps before it are */
  li:last-child {
    flex: 0 1 auto;
  }
  li.crumb-short {
    flex: none;
    min-width: 0;
  }
  .crumb-step,
  .crumb-link,
  .crumb-here {
    flex: 0 1 auto;
    min-width: 4em;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .crumb-short > * {
    min-width: 0;
  }
  li + li::before {
    content: "›";
    flex: none;
    width: 6px;
    margin: 0 6px;
    text-align: center;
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
    color: var(--panel-text);
    font-weight: 600;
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
