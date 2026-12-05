<script lang="ts">
  // The gallery of the look: the type, the tokens of theme.css, the colours of the 3-D view and
  // each block of the page (src/lib/blocks) in its states. It needs no server. It is the page
  // that a person reads to judge the look, and that the picture script of a task takes.
  //
  // A cell `data-force="hover"` or `data-force="focus"` holds a sample of a block: the picture
  // script forces that state on the last control of the cell (a page cannot hold a pointer on
  // two controls). In a browser, point at the control or press Tab.
  //
  // The tree is the tree of the MiniPOC from the recorded session of the tests, with the eyes
  // of SOURCES. The second sample has marks that the record has not (a fault, a busy check, a
  // check that did not run): they are made here, for the look only. The parameters card and
  // the tabs of the files show in their states with made messages.
  import type { Snippet } from "svelte";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import ChevronRightIcon from "@lucide/svelte/icons/chevron-right";
  import Button from "#lib/blocks/Button.svelte";
  import Card from "#lib/blocks/Card.svelte";
  import Chip from "#lib/blocks/Chip.svelte";
  import Command from "#lib/blocks/Command.svelte";
  import Icon, { ICON_NAMES } from "#lib/blocks/Icon.svelte";
  import Mark from "#lib/blocks/Mark.svelte";
  import Popover from "#lib/blocks/Popover.svelte";
  import Segmented from "#lib/blocks/Segmented.svelte";
  import Switch from "#lib/blocks/Switch.svelte";
  import Tabs from "#lib/blocks/Tabs.svelte";
  import TextInput from "#lib/blocks/TextInput.svelte";
  import Tool from "#lib/blocks/Tool.svelte";
  import Tooltip from "#lib/blocks/Tooltip.svelte";
  import Tree, { type Row } from "#lib/blocks/Tree.svelte";
  // the kit has no block yet for these four: no panel of the page uses them
  import { buttonVariants } from "#lib/kit/button/index.ts";
  import * as Collapsible from "#lib/kit/collapsible/index.ts";
  import * as DropdownMenu from "#lib/kit/dropdown-menu/index.ts";
  import { ScrollArea } from "#lib/kit/scroll-area/index.ts";
  import { Separator } from "#lib/kit/separator/index.ts";
  import type {
    Mark as MarkName,
    ParamsMessage,
    TreeMessage,
    TreeNode,
  } from "#lib/link/protocol.ts";
  import ParametersCard from "#lib/panels/ParametersCard.svelte";
  import TabStrip, { type Tab } from "#lib/panels/TabStrip.svelte";
  import { followTitle } from "#lib/panels/ribbon.ts";
  import { rowsOf } from "#lib/panels/tree.ts";
  import { ParamChanges } from "#lib/state/params.svelte.ts";
  import record from "#lib/testing/minipoc/session.json";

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

  const MARKS: { mark: MarkName; word: string; token: string }[] = [
    { mark: "checked", word: "checked", token: "--mark-checked" },
    { mark: "fault", word: "fault", token: "--mark-fault" },
    { mark: "busy", word: "waits, runs", token: "--mark-busy" },
    { mark: "unchecked", word: "not checked", token: "--mark-unchecked" },
  ];

  /** The messages of the open of the recorded MiniPOC. */
  const opening = (record as unknown as { type: string }[][])[0];
  /** The tree of the recorded MiniPOC. */
  const recorded = (
    opening.find((message) => message.type === "tree") as TreeMessage
  ).nodes;
  /** The params message of the recorded MiniPOC. */
  const recordedParams = opening.find(
    (message) => message.type === "params",
  ) as ParamsMessage;
  /** The rows of SOURCES whose eye is off: their things are hidden in the view. */
  let hidden = $state.raw<ReadonlySet<string>>(
    new Set(["files/assets/MINIPOC_2m_cut.stl"]),
  );
  /** The eye of a row: a row of SOURCES has one. */
  const eyeOf = (id: string): boolean | null =>
    id.startsWith("files/") ? !hidden.has(id) : null;
  const eyed = (id: string, on: boolean) => {
    const next = new Set(hidden);
    if (on) next.delete(id);
    else next.add(id);
    hidden = next;
  };
  /** The marks of the second sample, by the id of the row, with the note of the row. */
  const SAMPLE_MARKS: Record<string, [MarkName, string]> = {
    "files/assets/MINIPOC_2m_cut.stl": [
      "unchecked",
      "sample: the file is not read",
    ],
    foils: ["fault", "sample: a part has a fault"],
    "foils/front_foil": ["fault", "sample: a check of this part failed"],
    mesh: ["busy", "sample: the mesh is made"],
    checks: ["unchecked", "sample: the checks did not run"],
  };
  const withMarks = (nodes: TreeNode[]): TreeNode[] =>
    nodes.map((node) => {
      const sample = SAMPLE_MARKS[node.id];
      const children = withMarks(node.children);
      return sample === undefined
        ? { ...node, children }
        : { ...node, mark: sample[0], note: sample[1], children };
    });
  /** A file row with a long name, for the ellipsis and the hover text. */
  const LONG: Row = {
    id: "long",
    label: "assets/front_foil_planform_from_the_step_file_of_october.stp",
    icon: "reference",
    mark: "checked",
    hover: "checked · reference file",
    header: false,
    eye: true,
    built: false,
    children: [],
  };
  const TREES: { name: string; note: string; rows: Row[]; width: number }[] =
    $derived([
      {
        name: "as recorded",
        note: "The record with the eyes of SOURCES: one file is hidden. The mark ▣: a part is built from the file.",
        rows: rowsOf(recorded, null, eyeOf),
        width: 260,
      },
      {
        name: "each mark",
        note: "A fault, a mesh that is made and checks that did not run, made for this sample.",
        rows: rowsOf(withMarks(recorded)),
        width: 260,
      },
      {
        name: "narrow",
        note: "At the least width, a long name ends with an ellipsis; its hover text has all of it.",
        rows: [
          {
            id: "s",
            label: "SOURCES",
            icon: "section",
            mark: null,
            hover: null,
            header: true,
            eye: null,
            built: false,
            children: [LONG],
          },
        ],
        width: 220,
      },
    ]);
  const START = [
    "s/sources",
    "s/craft",
    "s/solve",
    "s/results",
    "foils",
    "foils/front_foil",
    "struts",
    "checks",
    "s",
  ];
  /** The open rows of the second sample: each mark shows with no scroll. */
  const FEWER = ["s/sources", "s/craft", "s/solve", "foils"];
  /** The open rows and the selected row of each sample tree. */
  let opens = $state.raw(
    [0, 1, 2].map((k) => new Set(k === 1 ? FEWER : START)),
  );
  let chosen = $state<(string | null)[]>([
    "struts/rudder_port",
    "foils/front_foil",
    null,
  ]);
  const toggled = (k: number, id: string, open: boolean) => {
    const next = new Set(opens[k]);
    if (open) next.add(id);
    else next.delete(id);
    opens = opens.map((set, each) => (each === k ? next : set));
  };
  /** One row for the states of a row: the group Foils, with its rows below it. */
  const FEW: Row[] = rowsOf(recorded)[1].children.slice(1, 2);
  let fewOpen = $state.raw<ReadonlySet<string>>(new Set());
  const fewToggled = (id: string, open: boolean) => {
    const next = new Set(fewOpen);
    if (open) next.add(id);
    else next.delete(id);
    fewOpen = next;
  };

  // the state of the samples: each control of the gallery acts
  let last = $state("none");
  let own = $state({
    loft: true,
    lattice: false,
    outlines: true,
    hinges: false,
    editor: true,
  });
  let camera = $state("perspective");
  let file = $state("minipoc.py");
  let filter = $state("");
  let small = $state(true);
  let width = $state(340);
  let closed = $state(0);
  let layersOpen = $state(false);
  let findOpen = $state(false);
  const FILES = [
    "minipoc.py",
    "minipoc.params.json",
    "assets/front_251017_v4.foil",
  ].map((id) => ({ id, label: id, title: `vessels/minipoc/${id}` }));

  /** The tabs of the page: the craft tab and the tabs of two source files. */
  let fileTabs = $state<Tab[]>([
    {
      id: null,
      label: "minipoc",
      title: "minipoc",
      icon: null,
      closable: false,
    },
    ...[
      ["assets/front_251017_v4.foil", "foil_file"],
      ["assets/MINIPOC_2m_cut.stl", "reference"],
    ].map(([id, icon]) => ({
      id,
      label: id.slice(id.lastIndexOf("/") + 1),
      title: `vessels/minipoc/${id}`,
      icon,
      closable: true,
    })),
  ]);
  let tab = $state<string | null>("assets/front_251017_v4.foil");

  /** The parameters card in four states, with made params messages: the values written in
   *  the craft file, a set of the params file in use, a refusal of the server, a craft file
   *  that asks for no parameter. A change goes nowhere: it waits for its picture. */
  const PARAMS: {
    note: string;
    params: ParamsMessage;
    changes: ParamChanges;
  }[] = [
    { note: "The values written in the craft file", params: recordedParams },
    {
      note: "A set of the params file in use",
      params: {
        ...recordedParams,
        exists: true,
        use: "heavy",
        sets: ["heavy", "light"],
        parameters: recordedParams.parameters.map((p, k) =>
          k === 0 ? { ...p, value: 70 } : p,
        ),
      },
    },
    {
      note: "A refusal of the server",
      params: {
        ...recordedParams,
        exists: true,
        use: "heavy",
        sets: ["heavy"],
        refused: "the set light is not in the params file",
      },
    },
    {
      note: "A craft file that asks for no parameter",
      params: { ...recordedParams, parameters: [] },
    },
  ].map((sample) => ({
    ...sample,
    changes: new ParamChanges((name, value) => (last = `${name} ${value}`)),
  }));
  const CAMERAS = [
    { value: "perspective", label: "Perspective" },
    { value: "orthographic", label: "Orthographic" },
  ];
  /** The items of Quick find: the parts of the record and three actions. */
  const FIND = [
    ...rowsOf(recorded)[1]
      .children.filter((group) =>
        ["foils", "struts", "pods"].includes(group.id),
      )
      .flatMap((group) => group.children)
      .map((row) => ({ id: row.id, label: row.label, hint: row.icon })),
    { id: "fit", label: "Fit", hint: "action" },
    { id: "isolate", label: "Isolate", hint: "action" },
    { id: "editor", label: "Follow in the editor", hint: "tool" },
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
    <span class="sample" style:background={`var(${name})`}></span>
    <span class="token">{name}</span>
    <span class="value">{values[name]}</span>
    <span class="note">{note}</span>
  </li>
{/snippet}

{#snippet states(name: string, sample: Snippet<[boolean]>, disabled: boolean)}
  <tr>
    <th scope="row">{name}</th>
    <td>{@render sample(false)}</td>
    <td data-force="hover">{@render sample(false)}</td>
    <td data-force="focus">{@render sample(false)}</td>
    <td>
      {#if disabled}{@render sample(true)}{:else}
        <span class="muted">no such state</span>
      {/if}
    </td>
  </tr>
{/snippet}

{#snippet button(disabled: boolean)}
  <Button
    label="Isolate"
    title="Isolate: hide the other parts"
    {disabled}
    onclick={() => (last = "Isolate")}
  />
{/snippet}
{#snippet action(_disabled: boolean)}
  <Tool
    label="Fit"
    icon="fit"
    title="Fit: show all of the selected thing"
    onclick={() => (last = "Fit")}
  />
{/snippet}
{#snippet toolOn(_disabled: boolean)}
  <Tool
    label="Loft"
    icon="loft"
    pressed={own.loft}
    onclick={() => (own.loft = !own.loft)}
  />
{/snippet}
{#snippet toolOff(_disabled: boolean)}
  <Tool
    label="Lattice"
    icon="lattice"
    pressed={own.lattice}
    onclick={() => (own.lattice = !own.lattice)}
  />
{/snippet}
{#snippet segmented(_disabled: boolean)}
  <Segmented
    ariaLabel="camera"
    options={CAMERAS}
    value={camera}
    onchange={(value) => (camera = value)}
  />
{/snippet}
{#snippet tabs(_disabled: boolean)}
  <Tabs
    tabs={FILES.slice(0, 3)}
    value={file}
    ariaLabel="files"
    onchange={(id) => (file = id)}
  />
{/snippet}
{#snippet switches(disabled: boolean)}
  <Switch
    label="Loft"
    checked={own.loft}
    {disabled}
    reason={disabled ? "not in this step" : undefined}
    onchange={(on) => (own.loft = on)}
  />
{/snippet}
{#snippet input(_disabled: boolean)}
  <div class="narrow">
    <TextInput
      label="Filter the tree"
      value={filter}
      placeholder="Filter the tree"
      onchange={(value) => (filter = value)}
    />
  </div>
{/snippet}
{#snippet row(_disabled: boolean)}
  <div class="few">
    <Tree
      rows={FEW}
      open={fewOpen}
      selected={null}
      label="one row"
      ontoggle={fewToggled}
      onselect={(id) => (last = id)}
    />
  </div>
{/snippet}
{#snippet menu(disabled: boolean)}
  <DropdownMenu.Root>
    <DropdownMenu.Trigger
      class={buttonVariants({ variant: "outline" })}
      {disabled}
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
{#snippet collapsible(disabled: boolean)}
  <Collapsible.Root open={!disabled} {disabled} class="group/fold fold">
    <Collapsible.Trigger class="fold-title">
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

<main class="gallery">
  <header>
    <h1>The look of the studio</h1>
    <p>
      The type, the tokens of <code>theme.css</code>, the colours of the 3-D
      view and each block of the page. Text is 13 px, a row is 28 px, a control
      is 24 px.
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
        The port rudder. Its frame is rake_port, and its sections come from one
        foil file.
      </dd>
      <dt>Label of a control, 13 px, weight 500</dt>
      <dd class="label">Follow in the editor</dd>
      <dt>Text of less weight, 13 px</dt>
      <dd class="muted">from minipoc.py, line 31</dd>
      <dt>Numbers, IBM Plex Mono 13 px</dt>
      <dd class="numbers">
        <span>0.485</span><span>-0.013361</span><span>12.5</span>
        <span>1.06 m</span><span>0O 1lI</span>
      </dd>
    </dl>
  </section>

  <section class="card density" aria-labelledby="density-title">
    <h2 id="density-title">Rows and chips</h2>
    <div class="rows">
      <div class="row field">
        <span class="muted">kind</span><span>strut</span>
        <Chip text="typed" />
      </div>
      <div class="row field">
        <span class="muted">frame</span><span>aft_rake</span>
        <Chip text="file" />
      </div>
      <div class="row field">
        <span class="muted">incidence_deg</span>
        <span class="number">-1.250</span>
        <Chip text="formula" tone="accent" />
      </div>
      <div class="row field">
        <span class="muted">upper</span><span>starboard</span>
        <Chip text="default" />
      </div>
    </div>
    <div class="rows chips">
      <Chip text="plain" />
      <Chip text="accent" tone="accent" />
      <Chip text="7 of 7 good" tone="good" />
      <Chip text="1 not good" tone="fault" />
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
      {#each MARKS as each (each.mark)}
        <li>
          <Mark mark={each.mark} word={each.word} />
          {each.word} <span class="value">{values[each.token]}</span>
        </li>
      {/each}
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
            <span class="flat" style:background={`var(--part-${k + 1})`}></span>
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
            <span class="flat lined" style:background={`var(--part-${k + 1})`}>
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
          <span class="flat" style:background="var(--reference-colour)"></span>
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

  <section class="trees" aria-labelledby="tree-title">
    <h2 id="tree-title">The tree</h2>
    <p class="muted">
      The arrow keys move the focus and open and close, Enter selects. A click
      on a row selects it and opens or closes it; a click on a section or on a
      chevron only opens or closes. Selected: {chosen
        .map((id) => id ?? "nothing")
        .join(", ")}.
    </p>
    <div class="columns">
      {#each TREES as tree, k (tree.name)}
        <figure style:width={`${tree.width}px`} data-tree={tree.name}>
          <figcaption>{tree.note}</figcaption>
          <div class="holder">
            <Card title="minipoc">
              <div class="bleed">
                <Tree
                  rows={tree.rows}
                  open={opens[k]}
                  selected={chosen[k]}
                  label={`The tree of the MiniPOC, ${tree.name}`}
                  ontoggle={(id, open) => toggled(k, id, open)}
                  onselect={(id) => (chosen[k] = id)}
                  oneye={k === 0 ? eyed : undefined}
                />
              </div>
            </Card>
          </div>
        </figure>
      {/each}
      <div class="beside">
        <figure>
          <figcaption>
            A card with a kind, a close button, a foot and a drag edge ({width} px;
            closed {closed} times)
          </figcaption>
          <Card
            title="rudder_port"
            kind="strut"
            bind:width
            minWidth={240}
            maxWidth={420}
            onclose={() => (closed += 1)}
          >
            <div class="row field">
              <span class="muted">frame</span><span>aft_rake_port</span>
              <Chip text="typed" />
            </div>
            <div class="row field">
              <span class="muted">stations</span>
              <span>rudder.stations.csv</span>
              <Chip text="file" />
            </div>
            <div class="row field">
              <span class="muted">from.incidence_deg</span>
              <span class="number">0.0</span>
              <Chip text="default" />
            </div>
            {#snippet foot()}
              <span class="jobs">
                <Mark mark="checked" word="done" /> 7 of 7 jobs done
              </span>
            {/snippet}
          </Card>
        </figure>
        <figure>
          <figcaption>A small card: its title only</figcaption>
          <div class="one">
            <Card title="Job status" bind:small>
              <p class="muted">2 jobs, 1 runs</p>
            </Card>
          </div>
        </figure>
      </div>
    </div>
  </section>

  <section class="card ribbon" aria-labelledby="ribbon-title">
    <h2 id="ribbon-title">Tools of the ribbon</h2>
    <p class="muted">
      An icon above its label. An action runs; a switch stays on. Last action: {last}.
    </p>
    <div class="bar" role="toolbar" aria-label="sample tools of a part">
      <span class="kind">Strut</span>
      <span class="rule" aria-hidden="true"></span>
      <Tool label="Isolate" icon="isolate" onclick={() => (last = "Isolate")} />
      <Tool label="Fit" icon="fit" onclick={() => (last = "Fit")} />
      <span class="rule" aria-hidden="true"></span>
      <Tool
        label="Loft"
        icon="loft"
        pressed={own.loft}
        onclick={() => (own.loft = !own.loft)}
      />
      <Tool
        label="Lattice"
        icon="lattice"
        pressed={own.lattice}
        onclick={() => (own.lattice = !own.lattice)}
      />
      <Tool
        label="Outlines"
        icon="outlines"
        pressed={own.outlines}
        onclick={() => (own.outlines = !own.outlines)}
      />
      <Tool
        label="Hinges"
        icon="flap"
        pressed={own.hinges}
        onclick={() => (own.hinges = !own.hinges)}
      />
      <span class="room"></span>
      <Tool
        label="Editor"
        icon="text"
        pressed={own.editor}
        title={followTitle(own.editor)}
        onclick={() => (own.editor = !own.editor)}
      />
    </div>
  </section>

  <section class="card new-cards" aria-labelledby="new-cards-title">
    <h2 id="new-cards-title">The parameters card and the tabs of the files</h2>
    <p class="muted">
      The tabs of the header: the craft tab, then a tab for each source file
      that the person opened. Active tab: {tab ?? "the craft"}.
    </p>
    <div class="tab-sample">
      <TabStrip
        tabs={fileTabs}
        active={tab}
        ongo={(id) => (tab = id)}
        onclose={(id) => {
          fileTabs = fileTabs.filter((each) => each.id !== id);
          if (tab === id) tab = null;
        }}
      />
    </div>
    <div class="params-samples" style:--params-width="300px">
      {#each PARAMS as sample (sample.note)}
        <figure>
          <figcaption>{sample.note}</figcaption>
          <ParametersCard
            params={sample.params}
            changes={sample.changes}
            onuse={(set) => (last = `use ${set ?? "the written values"}`)}
            load="good"
            running={null}
            error={null}
          />
        </figure>
      {/each}
    </div>
  </section>

  <section class="card icons" aria-labelledby="icons-title">
    <h2 id="icons-title">Icons</h2>
    <p class="muted">
      The kinds of the things of a craft are our drawings; the actions are icons
      of Lucide. A name with no drawing is a dot.
    </p>
    <ul>
      {#each [...ICON_NAMES, "a_new_kind"] as name (name)}
        <li><Icon {name} /> {name}</li>
      {/each}
    </ul>
  </section>

  <section class="card kit" aria-labelledby="kit-title">
    <h2 id="kit-title">The blocks in their states</h2>
    <table>
      <thead>
        <tr>
          <th scope="col">Block</th>
          <th scope="col">Rest</th>
          <th scope="col">Pointer on it</th>
          <th scope="col">Keyboard focus</th>
          <th scope="col">Disabled</th>
        </tr>
      </thead>
      <tbody>
        {@render states("Button", button, true)}
        {@render states("Tool, an action", action, false)}
        {@render states("Tool, a switch that is on", toolOn, false)}
        {@render states("Tool, a switch that is off", toolOff, false)}
        {@render states("Segmented", segmented, false)}
        {@render states("Tabs", tabs, false)}
        {@render states("Switch", switches, true)}
        {@render states("Text input", input, false)}
        {@render states("A row of the tree", row, false)}
      </tbody>
    </table>
  </section>

  <section class="card lists" aria-labelledby="open-title">
    <h2 id="open-title">Popover, tooltip, command list</h2>
    <div class="three">
      <figure>
        <figcaption>
          Popover: a small card from a button. It is {layersOpen
            ? "open"
            : "closed"}; Escape closes it.
        </figcaption>
        <Popover bind:open={layersOpen}>
          {#snippet trigger()}
            <Icon name="layers" /> Layers
          {/snippet}
          <Switch
            label="Loft"
            checked={own.loft}
            onchange={(on) => (own.loft = on)}
          />
          <Switch
            label="Lattice"
            checked={own.lattice}
            onchange={(on) => (own.lattice = on)}
          />
          <Switch
            label="Section outlines"
            checked={own.outlines}
            onchange={(on) => (own.outlines = on)}
          />
        </Popover>
      </figure>
      <figure>
        <figcaption>
          Tooltip: a hover text with content, on the pointer and on the focus
        </figcaption>
        <Tooltip>
          {#snippet trigger(props)}
            <button type="button" class="origin" {...props}>
              <Chip text="formula" tone="accent" />
            </button>
          {/snippet}
          <span class="formula">0.86759 - x_ref_lcb_m = 0.01759</span>
        </Tooltip>
      </figure>
      <figure>
        <figcaption>
          Command list: Quick find. It is {findOpen ? "open" : "closed"}; Escape
          closes it. Last: {last}.
        </figcaption>
        <Button
          label="Quick find"
          title="Quick find (Ctrl K)"
          onclick={() => (findOpen = true)}
        />
        <Command
          bind:open={findOpen}
          items={FIND}
          placeholder="Find a part or an action"
          onrun={(id) => (last = id)}
        />
      </figure>
    </div>
  </section>

  <section class="card lists" aria-labelledby="lists-title">
    <h2 id="lists-title">Components of the kit with no block yet</h2>
    <div class="three">
      <figure>
        <figcaption>Dropdown menu and collapsible</figcaption>
        <div class="pair">
          {@render menu(false)}
          {@render collapsible(false)}
        </div>
      </figure>
      <figure>
        <figcaption>Scroll area: eleven rows in the height of four</figcaption>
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
        <div class="rules">7 of 7 jobs done</div>
      </figure>
    </div>
  </section>
</main>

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
  .trees,
  .ribbon,
  .new-cards,
  .icons,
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
  code {
    font-family: var(--font-numbers);
  }
  .value {
    color: var(--panel-muted);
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

  /* rows of 28 px: a key, its value, the origin of the value as a chip */
  .density {
    display: flex;
    flex-direction: column;
  }
  .rows + .rows {
    margin-top: var(--gap);
    border-top: 1px solid var(--panel-border);
    padding-top: var(--gap);
  }
  .rows.chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .row {
    height: var(--row-height);
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 8px;
  }
  .row.inset {
    padding-left: 28px;
  }
  .row.field {
    padding: 0;
  }
  .row.field > :nth-child(2) {
    margin-left: auto;
  }

  /* the tree in its card, and a card with all its parts */
  .trees h2 {
    margin-bottom: 0;
  }
  .columns {
    display: flex;
    align-items: flex-start;
    gap: 24px;
    margin-top: var(--gap);
  }
  .columns figcaption {
    min-height: 60px;
  }
  .holder {
    display: flex;
    flex-direction: column;
    max-height: 800px;
  }
  .bleed {
    margin: -8px calc(-1 * var(--card-pad)) calc(-1 * var(--card-pad) + 4px);
    padding-top: 4px;
  }
  .beside {
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
  .one {
    width: var(--tree-width);
  }
  .jobs {
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--panel-muted);
  }

  /* a strip of tools at the height of the ribbon */
  .bar {
    display: flex;
    align-items: center;
    gap: 2px;
    height: var(--ribbon-height);
    margin-top: var(--gap);
    padding: 0 var(--gap);
    border: 1px solid var(--panel-border);
    border-radius: var(--control-radius);
  }
  .bar .kind {
    padding: 0 12px 0 4px;
    font-size: var(--font-size-title);
    font-weight: 600;
  }
  .bar .rule {
    align-self: stretch;
    width: 1px;
    margin: 8px 6px;
    background: var(--panel-border);
  }
  .bar .room {
    flex: 1;
  }
  /* the tabs on the ground of the header, with its rule under them */
  .tab-sample {
    display: flex;
    align-items: flex-end;
    height: var(--header-height);
    margin-top: var(--gap);
    padding: 0 var(--gap);
    border-bottom: 1px solid var(--panel-border);
  }
  .params-samples {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 24px;
    margin-top: 16px;
  }
  .icons ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(132px, 1fr));
    gap: 0 16px;
    margin-top: var(--gap);
  }
  .icons li {
    display: flex;
    align-items: center;
    gap: 8px;
    height: var(--row-height);
    color: var(--panel-muted);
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
  .sample {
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
  .pair {
    display: flex;
    align-items: flex-start;
    gap: 16px;
  }
  .narrow {
    width: 14em;
  }
  .few {
    width: 14em;
  }
  .formula {
    font-family: var(--font-numbers);
    white-space: nowrap;
  }
  .origin {
    display: inline-flex;
    border-radius: 10px;
  }
  .origin:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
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
