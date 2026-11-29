<script lang="ts">
  // The gallery of the look: the type, the tokens of theme.css, the colours of the 3-D view and
  // each component of the kit in its states. It needs no server. It is the page that a person
  // reads to judge the look, and that the picture script of a task takes.
  //
  // The cells `data-force="hover"` and `data-force="focus"` hold a control with `data-probe`:
  // the picture script forces that state on it (a page cannot hold a pointer on two controls).
  // In a browser, point at the control or press Tab.
  import type { Snippet } from "svelte";
  import CheckIcon from "@lucide/svelte/icons/check";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import CircleCheckIcon from "@lucide/svelte/icons/circle-check";
  import CircleDashedIcon from "@lucide/svelte/icons/circle-dashed";
  import LayersIcon from "@lucide/svelte/icons/layers";
  import LoaderCircleIcon from "@lucide/svelte/icons/loader-circle";
  import ScanIcon from "@lucide/svelte/icons/scan";
  import TriangleAlertIcon from "@lucide/svelte/icons/triangle-alert";
  import { Button, buttonVariants } from "#lib/kit/button/index.ts";
  import * as Collapsible from "#lib/kit/collapsible/index.ts";
  import * as Command from "#lib/kit/command/index.ts";
  import * as DropdownMenu from "#lib/kit/dropdown-menu/index.ts";
  import { Input } from "#lib/kit/input/index.ts";
  import * as Popover from "#lib/kit/popover/index.ts";
  import { ScrollArea } from "#lib/kit/scroll-area/index.ts";
  import { Separator } from "#lib/kit/separator/index.ts";
  import { Switch } from "#lib/kit/switch/index.ts";
  import * as Tabs from "#lib/kit/tabs/index.ts";
  import * as ToggleGroup from "#lib/kit/toggle-group/index.ts";
  import * as Tooltip from "#lib/kit/tooltip/index.ts";

  /** The words of Tol for the eight part colours, in the order of the tokens. */
  const PARTS = [
    "rose",
    "indigo",
    "green",
    "cyan, darker",
    "wine",
    "teal, darker",
    "olive, darker",
    "purple",
  ];
  const GROUNDS = [
    ["--view-background", "the 3-D view"],
    ["--panel-background", "a card"],
    ["--hover-background", "a row under the pointer"],
    ["--chosen-background", "the selected row, a tool that is on"],
    ["--panel-border", "the border of a card"],
    ["--control-border", "the edge of an input"],
  ];
  const TEXTS = [
    ["--panel-text", "text"],
    ["--panel-muted", "text of less weight"],
    ["--accent", "the accent: a link, the selection"],
    ["--fault-text", "a fault"],
  ];
  const SIZES = [
    "--header-height",
    "--ribbon-height",
    "--foot-height",
    "--row-height",
    "--control-height",
    "--gap",
    "--tree-width",
    "--panel-width",
    "--card-radius",
    "--control-radius",
  ];
  const NAMES = [
    ...GROUNDS.map(([name]) => name),
    ...TEXTS.map(([name]) => name),
    ...SIZES,
    ...PARTS.map((_, k) => `--part-${k + 1}`),
    "--mark-checked",
    "--mark-fault",
    "--mark-busy",
    "--mark-unchecked",
    "--reference-colour",
    "--frame-colour",
    "--hinge-colour",
    "--selection-colour",
    "--selection-casing",
  ];
  const THINGS = [
    "front_foil",
    "front_strut_port",
    "front_strut_stbd",
    "rudder_port",
    "rudder_stbd",
    "elevator_port",
    "elevator_stbd",
    "pod_port",
    "pod_stbd",
    "prop_port",
    "prop_stbd",
  ];

  /** The values of the tokens, read from the style sheet: the gallery has no copy of them. */
  let values = $state.raw<Record<string, string>>({});
  $effect(() => {
    const style = getComputedStyle(document.documentElement);
    values = Object.fromEntries(
      NAMES.map((name) => [name, long(style.getPropertyValue(name).trim())]),
    );
  });

  /** `#rgb` as `#rrggbb`: the build writes a colour in its short form. */
  function long(value: string): string {
    const short = /^#([0-9a-f])([0-9a-f])([0-9a-f])$/i.exec(value);
    return short === null
      ? value
      : `#${short[1]}${short[1]}${short[2]}${short[2]}${short[3]}${short[3]}`;
  }
</script>

{#snippet swatch(name: string, note: string)}
  <li class="swatch">
    <span class="chip" style:background={`var(${name})`}></span>
    <span class="token">{name}</span>
    <span class="value">{values[name]}</span>
    <span class="note">{note}</span>
  </li>
{/snippet}

{#snippet states(name: string, sample: Snippet<[boolean]>)}
  <tr>
    <th scope="row">{name}</th>
    <td>{@render sample(false)}</td>
    <td data-force="hover">{@render sample(false)}</td>
    <td data-force="focus">{@render sample(false)}</td>
    <td>{@render sample(true)}</td>
  </tr>
{/snippet}

{#snippet primary(disabled: boolean)}
  <Button {disabled} data-probe>Show text</Button>
{/snippet}
{#snippet outline(disabled: boolean)}
  <Button variant="outline" {disabled} data-probe>Isolate</Button>
{/snippet}
{#snippet ghost(disabled: boolean)}
  <Button variant="ghost" {disabled} data-probe>
    <ScanIcon data-icon="inline-start" /> Fit
  </Button>
{/snippet}
{#snippet large(disabled: boolean)}
  <Button variant="outline" size="lg" {disabled} data-probe>
    Quick find <kbd>Ctrl K</kbd>
  </Button>
{/snippet}
{#snippet small(disabled: boolean)}
  <Button
    variant="ghost"
    size="icon-sm"
    {disabled}
    aria-label="Close the panel"
    title="Close the panel"
    data-probe
  >
    <ChevronRightIcon />
  </Button>
{/snippet}
{#snippet toggles(disabled: boolean)}
  <ToggleGroup.Root
    type="multiple"
    variant="outline"
    value={["loft", "outlines"]}
    {disabled}
  >
    <ToggleGroup.Item value="loft">Loft</ToggleGroup.Item>
    <ToggleGroup.Item value="lattice" data-probe>Lattice</ToggleGroup.Item>
    <ToggleGroup.Item value="outlines">Outlines</ToggleGroup.Item>
    <ToggleGroup.Item value="frames">Frames</ToggleGroup.Item>
  </ToggleGroup.Root>
{/snippet}
{#snippet tabs(disabled: boolean)}
  <Tabs.Root value="aft">
    <Tabs.List>
      <Tabs.Trigger value="minipoc" {disabled} data-probe>
        minipoc.yaml
      </Tabs.Trigger>
      <Tabs.Trigger value="aft" {disabled}>aft.yaml</Tabs.Trigger>
      <Tabs.Trigger value="strut" {disabled}>front_strut.yaml</Tabs.Trigger>
    </Tabs.List>
  </Tabs.Root>
{/snippet}
{#snippet switches(disabled: boolean)}
  <div class="pair">
    <label><Switch checked {disabled} data-probe /> Loft</label>
    <label><Switch {disabled} /> Lattice</label>
  </div>
{/snippet}
{#snippet input(disabled: boolean)}
  <Input
    class="w-48"
    aria-label="Filter the tree"
    placeholder="a name or a part of it"
    {disabled}
    data-probe
  />
{/snippet}
{#snippet menu(disabled: boolean)}
  <DropdownMenu.Root>
    <DropdownMenu.Trigger
      class={buttonVariants({ variant: "outline" })}
      {disabled}
      data-probe
    >
      Views <ChevronDownIcon data-icon="inline-end" />
    </DropdownMenu.Trigger>
    <DropdownMenu.Content align="start" class="w-52">
      <DropdownMenu.Group>
        <DropdownMenu.Label>Look from</DropdownMenu.Label>
        <DropdownMenu.Item>
          Top <DropdownMenu.Shortcut>1</DropdownMenu.Shortcut>
        </DropdownMenu.Item>
        <DropdownMenu.Item data-probe-item>
          Side <DropdownMenu.Shortcut>2</DropdownMenu.Shortcut>
        </DropdownMenu.Item>
        <DropdownMenu.Item>
          Front <DropdownMenu.Shortcut>3</DropdownMenu.Shortcut>
        </DropdownMenu.Item>
        <DropdownMenu.Item disabled>Along the selected frame</DropdownMenu.Item>
      </DropdownMenu.Group>
      <DropdownMenu.Separator />
      <DropdownMenu.CheckboxItem checked>Perspective</DropdownMenu.CheckboxItem>
    </DropdownMenu.Content>
  </DropdownMenu.Root>
{/snippet}
{#snippet popover(disabled: boolean)}
  <Popover.Root>
    <Popover.Trigger
      class={buttonVariants({ variant: "outline" })}
      {disabled}
      data-probe
    >
      <LayersIcon data-icon="inline-start" /> Layers
    </Popover.Trigger>
    <Popover.Content align="start" class="w-56">
      <Popover.Header>
        <Popover.Title>Layers of all parts</Popover.Title>
        <Popover.Description>What the view draws.</Popover.Description>
      </Popover.Header>
      <div class="stack">
        <label><Switch checked /> Loft</label>
        <label><Switch /> Lattice</label>
        <label><Switch checked /> Section outlines</label>
      </div>
    </Popover.Content>
  </Popover.Root>
{/snippet}
{#snippet tooltip(disabled: boolean)}
  <Tooltip.Root>
    <Tooltip.Trigger
      class={buttonVariants({ variant: "outline", size: "icon" })}
      aria-label="Fit all in the view"
      {disabled}
      data-probe
    >
      <ScanIcon />
    </Tooltip.Trigger>
    <Tooltip.Content side="bottom" sideOffset={6}>
      Fit all in the view <kbd>F</kbd>
    </Tooltip.Content>
  </Tooltip.Root>
{/snippet}
{#snippet collapsible(disabled: boolean)}
  <Collapsible.Root open={!disabled} {disabled} class="group/fold fold">
    <Collapsible.Trigger class="fold-title" data-probe>
      <ChevronRightIcon
        class="size-3.5 transition-transform group-data-[state=open]/fold:rotate-90"
      />
      Stations <span class="count">5</span>
    </Collapsible.Trigger>
    <Collapsible.Content>
      <div class="fold-row">
        <span>le_x</span><span class="number">0.020</span>
      </div>
      <div class="fold-row">
        <span>le_z</span><span class="number">0.400</span>
      </div>
    </Collapsible.Content>
  </Collapsible.Root>
{/snippet}

<Tooltip.Provider delayDuration={200}>
  <main class="gallery">
    <header>
      <h1>The look of the studio</h1>
      <p>
        The type, the tokens of <code>theme.css</code>, the colours of the 3-D
        view and each component of the kit. Text is 13 px, a row is 28 px, a
        control is 24 px.
      </p>
    </header>

    <section class="card type" aria-labelledby="type-title">
      <h2 id="type-title">Type</h2>
      <dl>
        <dt>Heading, 18 px on 26, weight 600</dt>
        <dd class="heading">MiniPOC, two foils and two rudders</dd>
        <dt>Title, 15 px on 22, weight 600</dt>
        <dd class="title">rudder_port</dd>
        <dt>Text, 13 px on 20, weight 400</dt>
        <dd>
          The port copy of the piece aft. Its frame is aft_rake, and its
          stations come from one file.
        </dd>
        <dt>Label of a control, 13 px, weight 500</dt>
        <dd class="label">Show text</dd>
        <dt>Text of less weight, 13 px</dt>
        <dd class="muted">from aft.yaml, line 31</dd>
        <dt>Numbers, IBM Plex Mono 13 px</dt>
        <dd class="numbers">
          <span>0.485</span><span>-0.013361</span><span>12.5</span>
          <span>1.06 m</span><span>0O 1lI</span>
        </dd>
        <dt>Text of a craft file, IBM Plex Mono</dt>
        <dd class="code">
          rake: {"{"}axis: [0, 1, 0], servo: rake{"}"}
          <i># the rake axis of the aft frame</i>
        </dd>
      </dl>
    </section>

    <section class="card density" aria-labelledby="density-title">
      <h2 id="density-title">Rows and controls</h2>
      <div class="rows">
        <div class="row"><ChevronDownIcon class="size-3.5" /> Parts</div>
        <div class="row inset hover">front_foil</div>
        <div class="row inset chosen">
          rudder_port
          <CircleCheckIcon class="mark size-3.5" aria-label="checked" />
        </div>
        <div class="row inset">elevator_port</div>
      </div>
      <div class="rows">
        <div class="row field">
          <span class="muted">kind</span><span>strut</span>
        </div>
        <div class="row field">
          <span class="muted">incidence</span>
          <span class="number">-1.250 deg</span>
        </div>
        <div class="row field">
          <span class="muted">frame</span>
          <Input class="w-32" aria-label="frame" value="aft_rake" />
        </div>
        <div class="row field">
          <span class="muted">symmetric</span>
          <Switch checked aria-label="symmetric" />
        </div>
      </div>
    </section>

    <section class="card tokens" aria-labelledby="tokens-title">
      <h2 id="tokens-title">Grounds, borders and text</h2>
      <ul>
        {#each GROUNDS as [name, note] (name)}
          {@render swatch(name, note)}
        {/each}
      </ul>
      <ul>
        {#each TEXTS as [name, note] (name)}
          <li class="swatch">
            <span class="glyphs" style:color={`var(${name})`}>Aa 0.485</span>
            <span class="token">{name}</span>
            <span class="value">{values[name]}</span>
            <span class="note">{note}</span>
          </li>
        {/each}
      </ul>
    </section>

    <section class="card marks" aria-labelledby="marks-title">
      <h2 id="marks-title">Marks of a state</h2>
      <p class="muted">A mark is a shape and a word, never a colour only.</p>
      <ul>
        <li>
          <CircleCheckIcon class="size-4" style="color: var(--mark-checked)" />
          checked <span class="value">{values["--mark-checked"]}</span>
        </li>
        <li>
          <TriangleAlertIcon class="size-4" style="color: var(--mark-fault)" />
          fault <span class="value">{values["--mark-fault"]}</span>
        </li>
        <li>
          <LoaderCircleIcon class="size-4" style="color: var(--mark-busy)" />
          busy <span class="value">{values["--mark-busy"]}</span>
        </li>
        <li>
          <CircleDashedIcon
            class="size-4"
            style="color: var(--mark-unchecked)"
          />
          not checked <span class="value">{values["--mark-unchecked"]}</span>
        </li>
      </ul>
      <h2>Sizes</h2>
      <ul class="sizes">
        {#each SIZES as name (name)}
          <li>
            <span class="token">{name}</span>
            <span class="value">{values[name]}</span>
          </li>
        {/each}
      </ul>
    </section>

    <section class="view" aria-labelledby="view-title">
      <h2 id="view-title">On the ground of the 3-D view</h2>
      <div class="strip">
        <h3>The eight colours of the parts</h3>
        <ol>
          {#each PARTS as word, k (word)}
            <li>
              <span class="flat" style:background={`var(--part-${k + 1})`}
              ></span>
              <span class="token">--part-{k + 1}</span>
              <span class="value">{values[`--part-${k + 1}`]}</span>
              <span class="note">{word}</span>
            </li>
          {/each}
        </ol>
      </div>
      <div class="strip">
        <h3>A selected part: the outline, 3 px on a casing of 5 px</h3>
        <ol>
          {#each PARTS as word, k (word)}
            <li>
              <span
                class="flat outlined"
                style:background={`var(--part-${k + 1})`}
              ></span>
            </li>
          {/each}
          <li class="legend">
            <span class="token">--selection-colour</span>
            <span class="value">{values["--selection-colour"]}</span>
            <span class="token">--selection-casing</span>
            <span class="value">{values["--selection-casing"]}</span>
          </li>
        </ol>
      </div>
      <div class="strip">
        <h3>
          The marks over a part: the axis of a frame, 2 px; a hinge line, 3 px
        </h3>
        <ol>
          {#each PARTS as word, k (word)}
            <li>
              <span
                class="flat lined"
                style:background={`var(--part-${k + 1})`}
              >
                <span class="axis"></span><span class="hinge"></span>
              </span>
            </li>
          {/each}
          <li class="legend">
            <span class="token">--frame-colour</span>
            <span class="value">{values["--frame-colour"]}</span>
            <span class="token">--hinge-colour</span>
            <span class="value">{values["--hinge-colour"]}</span>
          </li>
        </ol>
      </div>
      <div class="strip reference">
        <h3>The ghost of a reference</h3>
        <ol>
          <li>
            <span class="flat" style:background="var(--reference-colour)"
            ></span>
            <span class="token">--reference-colour</span>
            <span class="value">{values["--reference-colour"]}</span>
            <span class="note">flat</span>
          </li>
          <li>
            <span class="flat ghost">
              <span style:background="var(--part-1)"></span>
              <span style:background="var(--part-4)"></span>
            </span>
            <span class="note">as drawn: 35 %, parts inside</span>
          </li>
          <li>
            <span class="flat ghost selected">
              <span style:background="var(--part-1)"></span>
              <span style:background="var(--part-4)"></span>
            </span>
            <span class="note">selected: the selection colour, 55 %</span>
          </li>
        </ol>
      </div>
    </section>

    <section class="card kit" aria-labelledby="kit-title">
      <h2 id="kit-title">The components of the kit</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Component</th>
            <th scope="col">Rest</th>
            <th scope="col">Pointer on it</th>
            <th scope="col">Keyboard focus</th>
            <th scope="col">Disabled</th>
          </tr>
        </thead>
        <tbody>
          {@render states("Button", primary)}
          {@render states("Button, outline", outline)}
          {@render states("Button, ghost with an icon", ghost)}
          {@render states("Button, 28 px", large)}
          {@render states("Button, icon 20 px", small)}
          {@render states("Toggle group", toggles)}
          {@render states("Tabs", tabs)}
          {@render states("Switch", switches)}
          {@render states("Input", input)}
          {@render states("Dropdown menu", menu)}
          {@render states("Popover", popover)}
          {@render states("Tooltip", tooltip)}
          {@render states("Collapsible", collapsible)}
        </tbody>
      </table>
    </section>

    <section class="card lists" aria-labelledby="lists-title">
      <h2 id="lists-title">Command, scroll area, separator</h2>
      <div class="three">
        <figure>
          <figcaption>
            Command: the first row is the pointed row, the last is disabled
          </figcaption>
          <Command.Root class="command" disableInitialScroll>
            <Command.Input placeholder="Find a thing or an action" />
            <Command.List>
              <Command.Empty>No thing has this name.</Command.Empty>
              <Command.Group heading="Parts">
                <Command.Item value="rudder_port">rudder_port</Command.Item>
                <Command.Item value="rudder_stbd">rudder_stbd</Command.Item>
                <Command.Item value="elevator_port">elevator_port</Command.Item>
              </Command.Group>
              <Command.Separator />
              <Command.Group heading="Actions">
                <Command.Item value="fit">
                  Fit all in the view <Command.Shortcut>F</Command.Shortcut>
                </Command.Item>
                <Command.Item value="isolate" disabled>
                  Isolate the selected thing
                </Command.Item>
              </Command.Group>
            </Command.List>
          </Command.Root>
        </figure>
        <figure>
          <figcaption>
            Scroll area: eleven rows in the height of four
          </figcaption>
          <ScrollArea class="scroll">
            {#each THINGS as thing (thing)}
              <div class="row inset">{thing}</div>
            {/each}
          </ScrollArea>
        </figure>
        <figure>
          <figcaption>Separator: a rule between rows, between tools</figcaption>
          <div class="rules">
            <span>Loft</span>
            <Separator orientation="vertical" />
            <span>Lattice</span>
            <Separator orientation="vertical" />
            <span>Outlines</span>
          </div>
          <Separator />
          <div class="rules">
            <CheckIcon class="size-3.5" /> 7 of 7 jobs done
          </div>
        </figure>
      </div>
    </section>
  </main>
</Tooltip.Provider>

<style>
  .gallery {
    height: 100vh;
    overflow: auto;
    padding: 24px 32px 48px;
    display: grid;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: 16px;
    align-content: start;
  }
  header,
  .view,
  .kit,
  .lists {
    grid-column: 1 / -1;
  }
  .type {
    grid-column: span 5;
  }
  .density {
    grid-column: span 3;
  }
  .tokens {
    grid-column: span 4;
    grid-row: span 2;
  }
  .marks {
    grid-column: span 8;
  }
  header p {
    max-width: 72ch;
    color: var(--panel-muted);
  }
  h1 {
    font-size: var(--font-size-heading);
    line-height: 26px;
    font-weight: 600;
  }
  h2 {
    font-size: var(--font-size-title);
    line-height: 22px;
    font-weight: 600;
    margin-bottom: var(--gap);
  }
  h3 {
    font-weight: 500;
    margin-bottom: 6px;
  }
  .card {
    background: var(--panel-background);
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
    box-shadow: var(--card-shadow);
    padding: 12px 16px 16px;
  }
  .muted,
  .note {
    color: var(--panel-muted);
  }
  .token,
  .value,
  .number,
  .numbers,
  .code,
  code,
  kbd {
    font-family: var(--font-numbers);
  }
  .value {
    color: var(--panel-muted);
  }
  kbd {
    color: inherit;
    opacity: 0.75;
    margin-left: 6px;
  }

  /* the type scale */
  .type dl {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: 6px 16px;
    align-items: baseline;
  }
  .type dt {
    color: var(--panel-muted);
  }
  .heading {
    font-size: var(--font-size-heading);
    line-height: 26px;
    font-weight: 600;
  }
  .title {
    font-size: var(--font-size-title);
    line-height: 22px;
    font-weight: 600;
  }
  .label {
    font-weight: 500;
  }
  .numbers {
    display: flex;
    gap: 16px;
  }
  .code i {
    display: block;
    color: var(--code-comment);
  }

  /* rows of 28 px with controls of 24 px */
  .density {
    display: flex;
    flex-direction: column;
  }
  .rows + .rows {
    margin-top: var(--gap);
    border-top: 1px solid var(--panel-border);
    padding-top: var(--gap);
  }
  .row {
    height: var(--row-height);
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 8px;
    border-radius: var(--control-radius);
  }
  .row.inset {
    padding-left: 28px;
  }
  .row.hover {
    background: var(--hover-background);
  }
  .row.chosen {
    background: var(--chosen-background);
    font-weight: 500;
  }
  .row :global(.mark) {
    margin-left: auto;
    color: var(--mark-checked);
  }
  .row.field {
    justify-content: space-between;
    padding: 0;
  }

  /* the swatches */
  .tokens ul + ul {
    margin-top: 12px;
    border-top: 1px solid var(--panel-border);
    padding-top: 12px;
  }
  .swatch {
    display: grid;
    grid-template-columns: 64px 12.5em 5em;
    column-gap: 12px;
    align-items: center;
    min-height: var(--row-height);
  }
  .swatch .note {
    grid-column: 2 / -1;
    margin-top: -4px;
    margin-bottom: 4px;
  }
  .chip {
    grid-row: span 2;
    height: 36px;
    border: 1px solid var(--control-border);
    border-radius: var(--control-radius);
  }
  .glyphs {
    grid-row: span 2;
    font-weight: 500;
  }
  .marks ul {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 32px;
    margin-bottom: 16px;
  }
  .marks li {
    display: flex;
    align-items: center;
    gap: 6px;
    height: var(--row-height);
  }
  .marks .sizes {
    display: grid;
    grid-template-columns: repeat(5, max-content);
    margin-bottom: 0;
  }

  /* the flat samples on the ground of the view */
  .view {
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
    padding: 12px 16px 16px;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 20px 32px;
  }
  .view h2 {
    grid-column: 1 / -1;
    margin-bottom: 0;
  }
  .strip:first-of-type {
    grid-column: 1 / -1;
  }
  .strip ol {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
  }
  .strip li {
    display: grid;
    width: 148px;
  }
  .strip li:has(.outlined),
  .strip li:has(.lined) {
    width: 48px;
  }
  .strip.reference li {
    width: 140px;
  }
  .strip li.legend {
    width: auto;
    grid-template-columns: max-content max-content;
    column-gap: 12px;
    align-content: center;
  }
  .flat {
    display: block;
    height: 56px;
    margin-bottom: 4px;
    position: relative;
  }
  .outlined,
  .lined {
    height: 40px;
  }
  /* 1 px of casing, 3 px of colour, 1 px of casing: as the view draws the outline */
  .outlined {
    box-shadow:
      0 0 0 1px var(--selection-casing),
      0 0 0 4px var(--selection-colour),
      0 0 0 5px var(--selection-casing);
    margin: 5px;
  }
  .axis,
  .hinge {
    position: absolute;
    left: -6px;
    right: -6px;
  }
  .axis {
    top: 12px;
    height: 2px;
    background: var(--frame-colour);
  }
  .hinge {
    top: 25px;
    height: 3px;
    background: var(--hinge-colour);
  }
  .ghost {
    background: color-mix(in srgb, var(--reference-colour) 35%, transparent);
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
  }
  .ghost.selected {
    background: color-mix(in srgb, var(--selection-colour) 55%, transparent);
  }
  .ghost span {
    width: 44px;
    height: 20px;
    opacity: 0.65;
  }

  /* the states of the components */
  table {
    border-collapse: collapse;
    width: 100%;
  }
  th {
    text-align: left;
    font-weight: 500;
    color: var(--panel-muted);
  }
  th,
  td {
    padding: 6px 16px 6px 0;
    border-top: 1px solid var(--panel-border);
    vertical-align: top;
  }
  thead th {
    border-top: 0;
  }
  .pair,
  .stack {
    display: flex;
    gap: 16px;
  }
  .stack {
    flex-direction: column;
    gap: 0;
  }
  label {
    display: flex;
    align-items: center;
    gap: 8px;
    height: var(--row-height);
  }
  .gallery :global(.fold) {
    width: 12em;
  }
  .gallery :global(.fold-title) {
    display: flex;
    align-items: center;
    gap: 6px;
    width: 100%;
    height: var(--row-height);
    font-weight: 600;
    border-radius: var(--control-radius);
  }
  .gallery :global(.fold-title:hover) {
    background: var(--hover-background);
  }
  .gallery :global(.fold-title:disabled) {
    opacity: 0.5;
  }
  .count {
    font-weight: 400;
    color: var(--panel-muted);
  }
  .fold-row {
    display: flex;
    justify-content: space-between;
    height: var(--row-height);
    align-items: center;
    padding-left: 20px;
  }

  .three {
    display: grid;
    grid-template-columns: 22em 16em 1fr;
    gap: 32px;
    align-items: start;
  }
  figcaption {
    color: var(--panel-muted);
    margin-bottom: 6px;
  }
  .three :global(.command) {
    height: auto;
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
  }
  .three :global(.scroll) {
    height: calc(4 * var(--row-height));
    border: 1px solid var(--panel-border);
    border-radius: var(--card-radius);
  }
  .rules {
    display: flex;
    align-items: center;
    gap: 12px;
    height: var(--row-height);
  }
</style>
