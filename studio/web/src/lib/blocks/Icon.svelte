<script lang="ts" module>
  import type { Component } from "svelte";
  import AppWindowIcon from "@lucide/svelte/icons/app-window";
  import BoxIcon from "@lucide/svelte/icons/box";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import FileTextIcon from "@lucide/svelte/icons/file-text";
  import FocusIcon from "@lucide/svelte/icons/focus";
  import GridIcon from "@lucide/svelte/icons/grid-3x3";
  import LayersIcon from "@lucide/svelte/icons/layers";
  import LocateIcon from "@lucide/svelte/icons/locate";
  import PanelRightIcon from "@lucide/svelte/icons/panel-right";
  import PlusIcon from "@lucide/svelte/icons/plus";
  import ScanIcon from "@lucide/svelte/icons/scan";
  import SearchIcon from "@lucide/svelte/icons/search";
  import SplineIcon from "@lucide/svelte/icons/spline";
  import SquareIcon from "@lucide/svelte/icons/square";
  import XIcon from "@lucide/svelte/icons/x";

  // Our drawings, one file for each name (icons/<name>.svg): a line drawing on a grid of
  // 16 px, stroke 1.33 (the weight of a Lucide icon at 16 px), in the colour of the text.
  //   foil        a wing section: a round nose, a sharp trailing edge
  //   strut       a vertical blade below the line of the hull
  //   pod         a bulb below the stub of its blade
  //   propeller   a hub and three blades with skew
  //   shaft       a shaft line with a coupling, and the disc of the propeller from the side
  //   radar       a sensor that looks down: its box and two wave fronts
  //   body        the sign of a centre of gravity: a disc in quarters, two of them full (the
  //               mark of the total centre of gravity in the view)
  //   point_mass  a weight with its ring
  //   joint       a pivot with two arms and the arc of its angle
  //   frame       two axes from one origin
  //   flap        a wing section with its aft part turned down
  //   servo       an actuator: its body, its output disc and its horn
  //   piece       two copies, one each side of the centre plane
  //   gate        a value between its two limits
  //   reference   a CAD body: a box in cabinet projection
  //   source      a file with a wing section in it
  //   value       the sign of equality in a cell
  //   cadgroup    a patch of surface of a CAD body
  const files = import.meta.glob<string>("./icons/*.svg", {
    query: "?raw",
    import: "default",
    eager: true,
  });
  const OURS: Readonly<Record<string, string>> = Object.fromEntries(
    Object.entries(files).map(([path, svg]) => [
      path.slice("./icons/".length, -".svg".length),
      svg,
    ]),
  );

  /** The names that an icon of Lucide draws: the actions and the layers of the page. */
  const LUCIDE: Readonly<Record<string, Component>> = {
    text: FileTextIcon,
    text_card: PanelRightIcon,
    isolate: FocusIcon,
    fit: ScanIcon,
    loft: BoxIcon,
    lattice: GridIcon,
    outlines: SplineIcon,
    layers: LayersIcon,
    find: SearchIcon,
    stop: SquareIcon,
    close: XIcon,
    open_tab: AppWindowIcon,
    show_in_craft: LocateIcon,
    plus: PlusIcon,
    chevron: ChevronDownIcon,
  };

  /** The names that have a drawing, ours first. */
  export const ICON_NAMES: readonly string[] = [
    ...Object.keys(OURS),
    ...Object.keys(LUCIDE),
  ];
</script>

<script lang="ts">
  // An icon by its name: a drawing of our own (the kinds of the things of a craft are not in
  // an icon set), else an icon of Lucide, else a plain dot. An unknown name is not an error:
  // the server can send a new kind before the page has its drawing. The icon is 16 px; a
  // parent sets `--icon-size` for another size. It has no name of its own for a screen
  // reader: the label beside it says what it is.
  type Props = { name: string };
  let { name }: Props = $props();

  const ours = $derived(OURS[name]);
  const Lucide = $derived(LUCIDE[name]);
</script>

<span class="icon" data-icon={name} aria-hidden="true">
  {#if ours !== undefined}
    <!-- the text of a file of the repository: it is not from a person or the server -->
    {@html ours}
  {:else if Lucide !== undefined}
    <Lucide />
  {:else}
    <svg viewBox="0 0 16 16">
      <circle cx="8" cy="8" r="1.75" fill="currentColor" />
    </svg>
  {/if}
</span>

<style>
  .icon {
    display: inline-flex;
    flex: none;
    width: var(--icon-size, 16px);
    height: var(--icon-size, 16px);
  }
  .icon :global(svg) {
    width: 100%;
    height: 100%;
  }
</style>
