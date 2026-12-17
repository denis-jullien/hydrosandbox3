<script lang="ts" module>
  import type { Component } from "svelte";
  import ArchiveIcon from "@lucide/svelte/icons/archive";
  import BoxIcon from "@lucide/svelte/icons/box";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import FileSpreadsheetIcon from "@lucide/svelte/icons/file-spreadsheet";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import EyeOffIcon from "@lucide/svelte/icons/eye-off";
  import FileTextIcon from "@lucide/svelte/icons/file-text";
  import FocusIcon from "@lucide/svelte/icons/focus";
  import GridIcon from "@lucide/svelte/icons/grid-3x3";
  import LayersIcon from "@lucide/svelte/icons/layers";
  import ListChecksIcon from "@lucide/svelte/icons/list-checks";
  import ScanIcon from "@lucide/svelte/icons/scan";
  import SearchIcon from "@lucide/svelte/icons/search";
  import SettingsIcon from "@lucide/svelte/icons/settings";
  import SplineIcon from "@lucide/svelte/icons/spline";
  import WavesIcon from "@lucide/svelte/icons/waves";

  // Our drawings, one file for each name (icons/<name>.svg): a line drawing on a grid of
  // 16 px, stroke 1.33 (the weight of a Lucide icon at 16 px), in the colour of the text.
  // The server gives these names in the rows of the tree (the `icon` of a node,
  // studio/server/hydrosandbox_studio/documents.py):
  //   foil        a wing section: a round nose, a sharp trailing edge
  //   strut       a vertical blade below the line of the hull
  //   pod         a bulb below the stub of its blade
  //   propeller   a hub and three blades with skew
  //   radar       a sensor that looks down: its box and two wave fronts
  //   body        the sign of a centre of gravity: a disc in quarters, two of them full (the
  //               mark of the total centre of gravity in the view)
  //   point_mass  a weight with its ring
  //   joint       a pivot with two arms and the arc of its angle
  //   mount       two axes from one origin
  //   flap        a wing section with its aft part turned down
  //   actuator    its body, its output disc and its horn
  //   reference   a CAD body: a box in cabinet projection (also the drawing of `solid_file`)
  //   foil_file   a file with a wing section in it
  // and in the rows of the section LIVE (`live_tree`, studio/server/hydrosandbox_studio/live.py):
  //   plant       a hull with its flag over a line of waves (the running plant)
  //   diagnostic  the line of a pulse (a status of the plant or of a node)
  //   plot        two axes and a curve (a plot card)
  // These names wait for rows that the server does not send yet:
  //   gate        a value between its two limits (a gate row below Checks)
  //   cadgroup    a patch of surface of a CAD body (a group of a reference)
  const files = import.meta.glob<string>("./icons/*.svg", {
    query: "?raw",
    import: "default",
    eager: true,
  });
  const drawn = Object.fromEntries(
    Object.entries(files).map(([path, svg]) => [
      path.slice("./icons/".length, -".svg".length),
      svg,
    ]),
  );
  /** Our drawings by name. A solid file is a CAD file, as a reference: the same drawing. */
  const OURS: Readonly<Record<string, string>> = {
    ...drawn,
    solid_file: drawn.reference,
  };

  /** The names that an icon of Lucide draws. From the server: the rows of SOLVE and RESULTS
   *  (`settings`, `mesh`, `checks`, `tables`, `results`). From the page: its actions, its
   *  layers (`water`: the calm-water plane of a live pose) and the eye of a row of SOURCES
   *  (`eye`, `eye_off`). */
  const LUCIDE: Readonly<Record<string, Component>> = {
    settings: SettingsIcon,
    mesh: GridIcon,
    checks: ListChecksIcon,
    tables: FileSpreadsheetIcon,
    results: ArchiveIcon,
    text: FileTextIcon,
    isolate: FocusIcon,
    fit: ScanIcon,
    loft: BoxIcon,
    lattice: GridIcon,
    outlines: SplineIcon,
    layers: LayersIcon,
    find: SearchIcon,
    chevron: ChevronDownIcon,
    eye: EyeIcon,
    eye_off: EyeOffIcon,
    water: WavesIcon,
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
