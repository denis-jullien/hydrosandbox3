// The shell of the page, mounted with no 3-D view: each card shows the state of the work
// (state/work.svelte.ts) and the scene of the craft.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import { Link } from "#lib/link/client.ts";
import type { ResultLine, TreeNode } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Tabs } from "#lib/state/tabs.svelte.ts";
import { takePictures } from "#lib/state/work.svelte.ts";
import {
  liveStep,
  recorded,
  recordedOf,
  recordedStep,
} from "#lib/testing/record.ts";
import { fakeSockets, type FakeSocket } from "#lib/testing/socket.ts";
import { craftScene } from "#lib/view/sets.ts";
import Workbench from "./Workbench.svelte";

let shell: ReturnType<typeof mount> | null = null;
let stop: (() => void) | null = null;
let link: Link | null = null;
afterEach(() => {
  if (shell !== null) unmount(shell);
  shell = null;
  stop?.();
  stop = null;
  link?.close();
  link = null;
  document.body.innerHTML = "";
});

/** Mount the shell on the first `upTo` steps of the record `name` (the small craft by
 *  default); the page takes each picture as +page.svelte does (`takePictures`). `work` is the
 *  work of the craft tab. */
function mounted(
  upTo?: number,
  name: "small" | "minipoc" = "small",
  session = new Session(),
) {
  const tabs = new Tabs();
  stop = $effect.root(() => takePictures(session, tabs));
  for (const { message } of recorded(
    name,
    upTo ?? (name === "small" ? 1 : undefined),
  ))
    session.receive(message, {});
  flushSync();
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      // the scene of the craft, as +page.svelte gives it
      get scene() {
        return session.scene === null ? null : craftScene(session.scene);
      },
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      oncards: () => {},
    },
  });
  return { session, work: tabs.craft, tabs };
}

const panel = () =>
  document.querySelector('[data-panel="selection"]')?.textContent ?? "";
const filter = () =>
  document.querySelector<HTMLInputElement>(
    'input[aria-label="Filter the tree"]',
  )?.value ?? "";

test("each card shows the work: the panel card the selection, the tree card the filter; a clear closes the panel card", () => {
  const { work } = mounted();
  flushSync();
  expect(document.querySelector('[data-panel="selection"]')).toBe(null);
  work.selection.select(["wing"], "tree");
  work.filter = "fla";
  flushSync();
  expect(panel()).toContain("wing");
  expect(filter()).toBe("fla");
  work.selection.clear();
  flushSync();
  expect(document.querySelector('[data-panel="selection"]')).toBe(null);
});

test("a load that fails changes neither the selection nor the isolation; the header has the band", () => {
  const { session, work } = mounted(2);
  work.selection.select(["wing"], "tree");
  work.layers.isolate(["wing", "strut"]);
  flushSync();
  const things = work.selection.things;
  const isolated = work.layers.isolated;
  for (const { message } of recordedStep("small", 3))
    session.receive(message, {});
  flushSync();
  expect(session.old).toBe(true);
  expect(work.selection.things).toBe(things);
  expect(work.layers.isolated).toBe(isolated);
  expect(panel()).toContain("wing");
  expect(document.body.textContent).toContain("old: small.py has 1 error");
  // the first text again: the same things, so the selection stays
  for (const { message } of recordedStep("small", 4))
    session.receive(message, {});
  flushSync();
  expect(work.selection.things).toEqual(["wing"]);
  expect(work.layers.isolated).toEqual(["wing", "strut"]);
  expect(document.body.textContent).not.toContain("small.py has 1 error");
});

test("a load that fails at the open: the tree card says the error, not that it waits", () => {
  const { session } = mounted(0);
  const open = recorded("small", 1);
  for (const { message } of [open[0], ...recordedStep("small", 3)])
    session.receive(message, {});
  flushSync();
  const tree = document.querySelector('[data-panel="tree"]')!.textContent;
  expect(tree).toContain("small.py has 1 error");
  expect(tree).not.toContain("waiting for the craft");
});

test("the card of a thing shows its rows as the worker gives them, in their order", () => {
  const { work } = mounted();
  work.selection.select(["body"], "tree");
  flushSync();
  const rows = [
    ...document.querySelectorAll<HTMLElement>(
      '[data-panel="selection"] [data-group="values"] [data-row]',
    ),
  ].map((row) => [
    row.querySelector(".value-label")?.textContent,
    row.querySelector(".value-text")?.textContent,
  ]);
  const body = recordedOf("small", "craft", 1).things.body;
  expect(rows).toEqual(body.rows.map((row) => [row.label, row.text]));
  expect(rows[0]).toEqual(["mass", "12 kg"]);
  // the totals of the craft are those of the scene
  expect(panel()).toContain("14.000 kg");
});

test("the card of a part shows the jobs of its thing", () => {
  const { session, work } = mounted();
  session.receive(
    {
      type: "job",
      t_s: 0,
      id: 1001,
      picture: 1,
      name: "mesh",
      state: "running",
      fraction: null,
      message: null,
      thing: "wing",
      things: ["wing", "strut"],
    },
    {},
  );
  const jobs = () =>
    document.querySelector('[data-panel="selection"] [data-job="1001"]')
      ?.textContent ?? "";
  work.selection.select(["strut"], "tree");
  flushSync();
  expect(jobs()).toContain("mesh");
  // a part with no job: none
  work.selection.select(["stay"], "tree");
  flushSync();
  expect(jobs()).toBe("");
});

test("a long job name in the job card breaks only after _ and has the whole name as its hover text", () => {
  const { session } = mounted();
  const name = "reference minipoc_surfaces_and_points";
  session.receive(
    {
      type: "job",
      t_s: 0,
      id: 1002,
      picture: 1,
      name,
      state: "running",
      fraction: null,
      message: null,
      thing: null,
      things: [],
    },
    {},
  );
  flushSync();
  const card = document.querySelector('[data-panel="jobs"]')!;
  (card.querySelector("button") as HTMLElement).click(); // the card opens
  flushSync();
  const words = card.querySelector('[data-state="running"] .job-name')!;
  expect(words.textContent).toBe(name);
  expect(words.getAttribute("title")).toBe(name);
  expect(words.querySelectorAll("wbr")).toHaveLength(3);
});

test("the card of a frame, a part and a flap: the rows of the worker, and no other group of facts", () => {
  const { work } = mounted();
  const card = () => document.querySelector('[data-panel="selection"]')!;
  const values = () =>
    Object.fromEntries(
      [...card().querySelectorAll('[data-group="values"] [data-row]')].map(
        (row) => [
          row.querySelector(".value-label")?.textContent,
          row.querySelector(".value-text")?.textContent,
        ],
      ),
    );
  work.selection.select(["frames.rake"], "tree");
  flushSync();
  expect(values()["pivot"]).toBe("(0, 0, 0.3) m, body axes");
  expect(card().querySelector('[data-group="read"]')).toBe(null);
  work.selection.select(["wing"], "tree");
  flushSync();
  expect(card().querySelector('[data-group="read"]')).toBe(null);
  work.selection.selectTarget(
    { things: ["flaps.flap"], inside: "flaps.flap" },
    "tree",
  );
  flushSync();
  expect(values()["span"]).toBe("eta 0.6 to 1");
  expect(card().querySelector('[data-group="read"]')).toBe(null);
});

test("the card of the group Mesh: the state line of the row Mesh, no check row when all are good, each warning on its thing", () => {
  const { work } = mounted();
  work.selection.selectTarget({ group: "mesh", inside: null }, "tree");
  flushSync();
  const card = document.querySelector('[data-panel="selection"]')!;
  const line = card.querySelector("[data-mesh-state]")!;
  // the words and the mark of the server (the row Mesh of the tree)
  expect(line.textContent).toContain(
    "the mesh is current: 25 of 25 checks good",
  );
  expect(line.querySelector("[data-mark]")?.getAttribute("data-mark")).toBe(
    "checked",
  );
  expect(card.querySelectorAll("[data-check]")).toHaveLength(0);
  const warning = card.querySelector(
    '[data-group="warnings"] [data-warning="stay"]',
  );
  expect(warning?.textContent).toContain("strut 'stay': the last end is");
});

test("the card of the group Mesh lists only the checks that are not good: the part first as a link, then the check name", () => {
  const { session, work } = mounted();
  const solve = recordedOf("small", "solve", 1);
  const tree = recordedOf("small", "tree", 1);
  const [first, ...rest] = solve.checks;
  const bad = { ...first, state: "error" as const, mark: "fault" as const };
  session.receive({ ...solve, checks: [bad, ...rest] }, {});
  const note = "the mesh is current: 24 of 25 checks good";
  session.receive(
    {
      ...tree,
      nodes: tree.nodes.map((section) => ({
        ...section,
        children: section.children.map((row) =>
          row.id === "mesh"
            ? { ...row, state: "error" as const, mark: "fault" as const, note }
            : row,
        ),
      })),
    },
    {},
  );
  work.selection.selectTarget({ group: "mesh", inside: null }, "tree");
  flushSync();
  const card = document.querySelector('[data-panel="selection"]')!;
  const line = card.querySelector("[data-mesh-state]")!;
  expect(line.textContent).toContain(note);
  expect(line.querySelector("[data-mark]")?.getAttribute("data-mark")).toBe(
    "fault",
  );
  const rows = card.querySelectorAll("[data-check]");
  expect(rows).toHaveLength(1);
  const words = rows[0].textContent ?? "";
  expect(words.indexOf("wing")).toBeLessThan(words.indexOf(bad.name));
  const link = rows[0].querySelector("button")!;
  expect(link.textContent?.trim()).toBe("wing");
  link.click();
  flushSync();
  expect(work.selection.things).toEqual(["wing"]);
});

test("the card of a thing shows its warnings below its rows, with the sign ⚠", () => {
  const { work } = mounted();
  work.selection.select(["stay"], "tree");
  flushSync();
  const groups = [
    ...document.querySelectorAll('[data-panel="selection"] [data-group]'),
  ].map((group) => group.getAttribute("data-group"));
  expect(groups.slice(0, 2)).toEqual(["values", "warnings"]);
  const warning = document.querySelector(
    '[data-panel="selection"] [data-group="warnings"] [data-warning]',
  )!.textContent;
  expect(warning).toContain("⚠");
  expect(warning).toContain("strut 'stay': the last end is");
  expect(warning).not.toContain("declared at");
  // a thing with no warning has no such group
  work.selection.select(["wing"], "tree");
  flushSync();
  expect(
    document.querySelector('[data-panel="selection"] [data-group="warnings"]'),
  ).toBe(null);
});

test("while the mesh of the picture waits, a click on its row in the list of the chip selects the group Mesh", () => {
  const { session, work } = mounted(4);
  const step = recordedStep("small", 5);
  const waits = step.findIndex((r) => r.message.type === "solve");
  for (const { message } of step.slice(0, waits + 1))
    session.receive(message, {});
  flushSync();
  const chip = document.querySelector("[data-state-chip] button")!;
  expect(chip.textContent).toContain("checking");
  (chip as HTMLElement).click();
  flushSync();
  const mesh = [
    ...document.querySelectorAll<HTMLElement>("button[data-not-good-row]"),
  ].find((row) => row.textContent?.includes("Mesh"))!;
  expect(mesh.textContent).toContain("changed: shape");
  mesh.click();
  flushSync();
  expect(work.selection.group).toBe("mesh");
});

test("a row of SOURCES: its eye shows or hides its things and selects nothing; a double click opens the tab of its file with the placement, the curves and the sections in the panel; its close gives the craft tab back", () => {
  const { tabs, work } = mounted(undefined, "minipoc");
  const FRONT = "assets/front_251017_v4.foil";
  const AFT = "assets/aft_251017_v5_5cm.foil";
  const row = (file: string) =>
    document.querySelector<HTMLElement>(`[data-row="files/${file}"]`)!;
  // the mark of a built file and the eye
  expect(row(FRONT).querySelector("[data-built]")).not.toBe(null);
  expect(row("assets/MINIPOC_2m_cut.stl").querySelector("[data-built]")).toBe(
    null,
  );
  const eye = row(AFT).querySelector<HTMLButtonElement>("[data-eye]")!;
  expect(eye.getAttribute("aria-label")).toBe(`${AFT}: shown in the view`);
  eye.click();
  flushSync();
  expect(work.layers.eyeOf(`files/${AFT}`)).toBe(false);
  expect(work.selection.empty).toBe(true);
  expect(row(AFT).querySelector("[data-eye]")!.getAttribute("aria-label")).toBe(
    `${AFT}: hidden in the view`,
  );
  // no tab yet: the header has the name of the craft
  expect(document.querySelector('[role="tablist"]')).toBe(null);
  work.selection.select(["rudder_port"], "view");
  // a double click as a person makes it: two clicks, then the double click
  const doubleClick = (element: HTMLElement) => {
    for (const detail of [1, 2])
      element.dispatchEvent(new MouseEvent("click", { bubbles: true, detail }));
    element.dispatchEvent(
      new MouseEvent("dblclick", { bubbles: true, detail: 2 }),
    );
    flushSync();
  };
  doubleClick(row(FRONT));
  expect(tabs.active).toBe(FRONT);
  // the clicks of the double click do not change the selection of the craft tab
  expect(work.selection.things).toEqual(["rudder_port"]);
  const tabsShown = [...document.querySelectorAll('[role="tab"]')];
  expect(tabsShown.map((tab) => tab.textContent?.trim())).toEqual([
    "minipoc",
    "front_251017_v4.foil",
  ]);
  expect(tabsShown[1].getAttribute("aria-selected")).toBe("true");
  const card = document.querySelector('[data-panel="selection"]')!;
  expect(card.textContent).toContain("placement");
  expect(card.textContent).toContain("origin (0.86759, -0.372125, -0.04861) m");
  expect(
    [...card.querySelectorAll("[data-curve]")].map((each) =>
      each.getAttribute("data-curve"),
    ),
  ).toEqual(["chord_m", "sweep_m", "twist_deg", "section"]);
  expect(card.querySelectorAll("[data-curve] path").length).toBe(4 * 6);
  expect(card.querySelectorAll("[data-section]").length).toBeGreaterThan(0);
  // the eye of the craft tab is not the eye of the tab of the file
  expect(tabs.work.layers.eyeOf(`files/${AFT}`)).toBe(true);
  // a double click on another file in the tab of a file: its tab opens, and the tab that was
  // active keeps its selection
  const front = tabs.work;
  doubleClick(row(AFT));
  expect(tabs.active).toBe(AFT);
  expect(front.selection.things).toEqual([`files.${FRONT}`]);
  expect(tabs.work.selection.things).toEqual([`files.${AFT}`]);
  tabs.go(FRONT);
  flushSync();
  // the close: the craft tab with its selection and its eye
  document
    .querySelector<HTMLButtonElement>(
      '[aria-label="Close the tab front_251017_v4.foil"]',
    )!
    .click();
  flushSync();
  tabs.close(AFT);
  flushSync();
  expect(tabs.active).toBe(null);
  expect(document.querySelector('[role="tablist"]')).toBe(null);
  expect(work.selection.things).toEqual(["rudder_port"]);
  expect(work.layers.eyeOf(`files/${AFT}`)).toBe(false);
});

test("the tab of a file whose held source is not that of the craft shown has no curve: it says that the curves are made again, and while the job sources waits that they wait for it; a stop says so", () => {
  const { session, tabs } = mounted(undefined, "minipoc");
  const FRONT = "assets/front_251017_v4.foil";
  tabs.open(FRONT);
  flushSync();
  const card = () => document.querySelector('[data-panel="selection"]')!;
  const words = () =>
    card().querySelector("[data-source-wait]")?.textContent?.trim() ?? null;
  expect(card().querySelectorAll("[data-curve]").length).toBe(4);
  expect(words()).toBe(null);
  // the craft of a new picture: a new digest of the source of the front file
  const craft = structuredClone(session.craft!);
  craft.files = craft.files.map((file) =>
    file.shown === FRONT ? { ...file, source: "new digest" } : file,
  );
  session.receive({ ...craft, picture: 2 }, {});
  flushSync();
  expect(card().querySelectorAll("[data-curve]").length).toBe(0);
  expect(card().querySelectorAll("[data-section]").length).toBe(0);
  expect(words()).toBe("the curves and the axes of the file are made again");
  const job = {
    type: "job" as const,
    id: 2004,
    picture: 2,
    name: "sources",
    fraction: null,
    message: null,
    thing: null,
    things: [`files.${FRONT}`],
    t_s: 0,
  };
  session.receive({ ...job, state: "waiting" }, {});
  flushSync();
  expect(words()).toBe(
    "the curves and the axes of the file are made again: they wait for the job sources",
  );
  session.receive({ ...job, state: "stopped" }, {});
  session.receive(
    {
      type: "source",
      file: FRONT,
      digest: "new digest",
      error: { kind: "Stopped", message: "the job sources was stopped" },
      t_s: 0,
    },
    {},
  );
  flushSync();
  expect(words()).toBe(
    "the job sources was stopped: no curves. A change of the file or of its parts makes the curves again",
  );
  expect(card().querySelectorAll("[data-curve]").length).toBe(0);
});

test("a row of SOURCES by the keys: V shows or hides its things, O opens the tab of its file; the row says its eye and its keys", () => {
  const { tabs, work } = mounted(undefined, "minipoc");
  const FRONT = "assets/front_251017_v4.foil";
  const AFT = "assets/aft_251017_v5_5cm.foil";
  const row = (file: string) =>
    document.querySelector<HTMLElement>(`[data-row="files/${file}"]`)!;
  const press = (element: HTMLElement, key: string) => {
    element.dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
    );
    flushSync();
  };
  const eyeWords = (file: string) =>
    (row(file).getAttribute("aria-describedby") ?? "")
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent?.trim())
      .join(" ");
  expect(row(AFT).getAttribute("aria-keyshortcuts")).toBe("V O");
  expect(eyeWords(AFT)).toContain("shown in the view");
  press(row(AFT), "v");
  expect(work.layers.eyeOf(`files/${AFT}`)).toBe(false);
  expect(eyeWords(AFT)).toContain("hidden in the view");
  expect(work.selection.empty).toBe(true);
  press(row(AFT), "V");
  expect(work.layers.eyeOf(`files/${AFT}`)).toBe(true);
  // a click selects the file in the craft tab; O then opens its tab and does not undo the click
  row(FRONT).dispatchEvent(
    new MouseEvent("click", { bubbles: true, detail: 1 }),
  );
  flushSync();
  expect(work.selection.things).toEqual([`files.${FRONT}`]);
  press(row(FRONT), "o");
  expect(tabs.active).toBe(FRONT);
  expect(work.selection.things).toEqual([`files.${FRONT}`]);
  // the name of the eye button says its state; its hover text says what a click does
  const eye = () => row(AFT).querySelector<HTMLButtonElement>("[data-eye]")!;
  expect(eye().getAttribute("aria-label")).toBe(`${AFT}: shown in the view`);
  expect(eye().getAttribute("title")).toBe(`Hide ${AFT} in the view`);
  expect(eye().hasAttribute("aria-pressed")).toBe(false);
  eye().click();
  flushSync();
  expect(eye().getAttribute("aria-label")).toBe(`${AFT}: hidden in the view`);
  expect(eye().getAttribute("title")).toBe(`Show ${AFT} in the view`);
});

/** The shell on the open of the small record, with its session on a link of a fake socket:
 *  `socket` gets what the page sends; `reveals` gives each `reveal` that it sent. */
function linked() {
  const sockets = fakeSockets();
  const session = new Session();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  session.connect(link);
  const socket: FakeSocket = sockets.made[0];
  socket.open();
  const shown = mounted(1, "small", session);
  flushSync(); // the effects of the shell run before the first act, as in the page
  const reveals = () =>
    socket.sent
      .map((text) => JSON.parse(text))
      .filter((message) => message.type === "reveal");
  /** The server sends the `select` of an editor. */
  const select = (things: string[]) => {
    socket.frame(JSON.stringify({ type: "select", things, t_s: 0 }));
    flushSync();
  };
  return { ...shown, reveals, select };
}

const treeRow = (id: string) =>
  document.querySelector(`[data-panel="tree"] [data-row="${id}"]`);

test("a select of the editor selects its thing in the craft tab with the source editor; the tree shows its row; no reveal follows", () => {
  const { work, reveals, select } = linked();
  expect(treeRow("struts/stay")).toBe(null); // Struts is closed at the open
  select(["stay"]);
  expect(work.selection.things).toEqual(["stay"]);
  expect(work.selection.from).toBe("editor");
  expect(treeRow("struts/stay")?.getAttribute("aria-selected")).toBe("true");
  expect(reveals()).toEqual([]);
});

test("a select of the editor with no key of the craft changes nothing; a key that the craft does not have is dropped", () => {
  const { work, select } = linked();
  work.selection.select(["wing"], "tree");
  flushSync();
  const acts = work.selection.acts;
  select(["no_such"]);
  expect(work.selection.things).toEqual(["wing"]);
  expect(work.selection.from).toBe("tree");
  expect(work.selection.acts).toBe(acts);
  select(["stay", "no_such"]);
  expect(work.selection.things).toEqual(["stay"]);
});

test("a pick in the tree or in the view sends one reveal each time, with the line of the thing", () => {
  const { work, reveals } = linked();
  const code = recordedOf("small", "craft", 1).code;
  const wing = { type: "reveal", file: "small.py", line: 18, code };
  work.selection.select(["wing"], "tree");
  flushSync();
  expect(reveals()).toEqual([wing]);
  work.selection.select(["wing"], "tree"); // the same thing again
  flushSync();
  expect(reveals()).toEqual([wing, wing]);
  work.selection.select(["wing"], "view");
  flushSync();
  expect(reveals()).toEqual([wing, wing, wing]);
  // a thing with no line sends none, and a clear sends none
  work.selection.select(["files.hull.stl"], "tree");
  flushSync();
  expect(reveals()).toHaveLength(3);
  work.selection.clear();
  flushSync();
  expect(reveals()).toHaveLength(3);
});

test("the switch Editor stops the reveal of a pick", () => {
  const { work, reveals } = linked();
  const button = [...document.querySelectorAll("button")].find(
    (each) => each.textContent?.trim() === "Editor",
  )!;
  expect(button.getAttribute("aria-pressed")).toBe("true");
  button.click();
  flushSync();
  expect(button.getAttribute("aria-pressed")).toBe("false");
  work.selection.select(["wing"], "tree");
  flushSync();
  expect(reveals()).toEqual([]);
});

test("with the tab of a source file active, a select of the editor changes the selection of the craft tab only, and the tab stays", () => {
  const { tabs, reveals, select } = linked();
  // two picks: the count of the acts of the craft tab is not that of the new tab
  for (const thing of ["wing", "stay"]) {
    tabs.craft.selection.select([thing], "tree");
    flushSync();
  }
  expect(reveals()).toHaveLength(2);
  tabs.open("hull.stl");
  flushSync();
  // a change of the tab is not a pick: no reveal
  tabs.go(null);
  flushSync();
  tabs.go("hull.stl");
  flushSync();
  expect(reveals()).toHaveLength(2);
  expect(tabs.active).toBe("hull.stl");
  const inFile = tabs.work.selection.things;
  select(["stay"]);
  expect(tabs.active).toBe("hull.stl");
  expect(tabs.craft.selection.things).toEqual(["stay"]);
  expect(tabs.craft.selection.from).toBe("editor");
  expect(tabs.work.selection.things).toBe(inFile);
  expect(reveals()).toHaveLength(2);
});

/** A line of the kept results with its row key, and its row in the tree. */
function keptResult(label: string, row: string): [ResultLine, TreeNode] {
  return [
    {
      kind: "trim",
      label,
      key: "0123456789abcdef",
      state: "out of date",
      changed: ["mass"],
      older: 0,
      made_at: "2026-12-05T10:00:00Z",
      row,
    },
    {
      id: row,
      label,
      state: "old",
      note: "out of date: mass",
      count: null,
      thing: null,
      icon: "results",
      mark: "unchecked",
      inside: null,
      group: row,
      gate: null,
      built: false,
      shows: null,
      children: [],
    },
  ];
}

test("the card of a kept result shows its rows; when the result leaves the list and others stay, the card goes", () => {
  const { session, work } = mounted();
  const picture = session.craft!.picture;
  const first = keptResult("trim 6 m/s", "results/aaaaaaaaaaaa");
  const second = keptResult("trim 8 m/s", "results/bbbbbbbbbbbb");
  const show = (results: [ResultLine, TreeNode][]) => {
    session.receive(
      {
        type: "results",
        picture,
        state: "listed",
        message: null,
        store: "/kept",
        code: "c",
        no_device: null,
        lines: results.map(([line]) => line),
        t_s: 0,
      },
      {},
    );
    session.receive(
      {
        type: "tree",
        picture,
        nodes: session.tree.map((node) =>
          node.id === "s/results"
            ? { ...node, children: results.map(([, row]) => row) }
            : node,
        ),
        t_s: 0,
      },
      {},
    );
    flushSync();
  };
  show([first, second]);
  work.selection.selectGroup("results/aaaaaaaaaaaa", "tree");
  flushSync();
  const card = document.querySelector('[data-panel="selection"]')!;
  expect(card.textContent).toContain("trim 6 m/s");
  expect(
    card
      .querySelector('[data-row="state"]')
      ?.textContent?.includes("out of date: mass"),
  ).toBe(true);
  // a screen reader says the note one time: the mark beside it is hidden from it
  const mark = card.querySelector("[data-results-state] [data-mark]")!;
  expect(mark.closest('[aria-hidden="true"]')).not.toBe(null);
  show([second]);
  expect(document.querySelector('[data-panel="selection"]')).toBe(null);
  expect(work.selection.group).toBe(null);
});

test("the section LIVE: its rows after RESULTS, a click on Plant opens the Plant panel and on a status its panel; the band and the foot line follow the state of the tap", () => {
  // the live messages come on a link: their arrays are typed arrays
  const sockets = fakeSockets();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const linked = new Session();
  linked.connect(link);
  sockets.made[0].open();
  const { session, work } = mounted(undefined, "minipoc", linked);
  flushSync();
  const play = (name: Parameters<typeof liveStep>[0]) => {
    sockets.made[0].play(recordedStep("live_minipoc", liveStep(name)));
    flushSync();
  };
  const row = (id: string) =>
    document.querySelector<HTMLElement>(`[data-row="${id}"]`);
  const foot = () =>
    document.querySelector("[data-plant]")?.textContent?.trim() ?? null;
  // a page with no tap: LIVE is open with its one row
  expect(row("s/live")).not.toBe(null);
  expect(row("live/plant")?.getAttribute("aria-label")).toBe(
    "No link to a plant",
  );
  expect(foot()).toBe("no tap");
  const sections = [...document.querySelectorAll('[role="treeitem"]')]
    .map((each) => each.getAttribute("data-row"))
    .filter((id) => id?.startsWith("s/"));
  expect(sections).toEqual([
    "s/sources",
    "s/craft",
    "s/solve",
    "s/results",
    "s/live",
  ]);
  play("no plant");
  play("waiting");
  play("running");
  expect(foot()).toBe("plant running");
  // the rows Diagnostics and Plots open when they first come
  expect(row("live/diagnostics/hs_plant: timing")).not.toBe(null);
  expect(row("live/plots/flight")).not.toBe(null);
  row("live/plant")!.click();
  flushSync();
  expect(work.selection.things).toEqual(["live.plant"]);
  const card = () =>
    document.querySelector('[data-panel="selection"]') as HTMLElement;
  expect(card().querySelector("[data-live-state]")?.textContent).toContain(
    "running",
  );
  const rows = [
    ...card().querySelectorAll('[data-group="values"] [data-row]'),
  ].map((each) => each.getAttribute("data-row"));
  expect(rows).toContain("run file");
  expect(rows).toContain("craft");
  // the header has the crumb of the row
  expect(
    document.querySelector('nav[aria-label="Path of the selection"]')
      ?.textContent,
  ).toMatch(/Live\s*Plant/);
  row("live/diagnostics/hs_plant: timing")!.click();
  flushSync();
  expect(card().textContent).toContain("hs_plant: timing");
  expect(card().querySelector("[data-level]")?.textContent).toContain("ok");
  const status = [
    ...card().querySelectorAll('[data-group="status"] [data-row]'),
  ].map((each) => each.getAttribute("data-row"));
  expect(status).toEqual(["message", "hardware id", "sim time of the message"]);
  expect(
    card().querySelector('[data-group="values"] [data-row="late_steps"]'),
  ).not.toBe(null);
  // stale: the band and the foot line say it; the selection stays at a new picture
  for (const step of [
    "paused",
    "step 4",
    "resumed",
    "running again",
    "reset",
    "waiting in epoch 1",
    "running in epoch 1",
    "stale",
  ] as const)
    play(step);
  expect(document.querySelector('[data-area="header"]')?.textContent).toContain(
    "No message from the plant for 5 s.",
  );
  expect(foot()).toBe("plant stale");
  play("no tap");
  expect(foot()).toBe("no tap");
  expect(
    document.querySelector('[data-area="header"]')?.textContent,
  ).not.toContain("No message from the plant");
});

test("a page always has LIVE: with a first load that failed, the tree card has the fault and the section LIVE alone; a click on Plant opens its panel and the crumb", () => {
  const sockets = fakeSockets();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  const socket = sockets.made[0];
  socket.open();
  const tabs = new Tabs();
  stop = $effect.root(() => takePictures(session, tabs));
  // the session, then a first load that fails: no craft
  socket.play([
    recorded("small", 1)[0],
    ...recordedStep("small", 3),
    ...recorded("live_minipoc", liveStep("running")),
  ]);
  flushSync();
  expect(session.craft).toBe(null);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      scene: null,
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      oncards: () => {},
    },
  });
  flushSync();
  const card = document.querySelector('[data-panel="tree"]')!;
  expect(card.textContent).toContain("small.py has 1 error");
  const sections = [...card.querySelectorAll('[role="treeitem"]')]
    .map((each) => each.getAttribute("data-row"))
    .filter((id) => id?.startsWith("s/"));
  expect(sections).toEqual(["s/live"]);
  const plant = card.querySelector<HTMLElement>('[data-row="live/plant"]')!;
  expect(plant.querySelector("[data-after]")?.textContent).toBe("running");
  plant.click();
  flushSync();
  expect(tabs.craft.selection.things).toEqual(["live.plant"]);
  const panelCard = document.querySelector('[data-panel="selection"]')!;
  expect(panelCard.querySelector("[data-live-state]")?.textContent).toContain(
    "running",
  );
  expect(
    document.querySelector('nav[aria-label="Path of the selection"]')
      ?.textContent,
  ).toMatch(/Live\s*Plant/);
  // a status row too
  card
    .querySelector<HTMLElement>(
      '[data-row="live/diagnostics/hs_plant: timing"]',
    )!
    .click();
  flushSync();
  expect(
    document.querySelector('[data-panel="selection"] [data-level]')
      ?.textContent,
  ).toContain("ok");
});

test("with LIVE and no craft the Plant panel has the words of 6.4: no plant, then no tap", () => {
  const sockets = fakeSockets();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  const socket = sockets.made[0];
  socket.open();
  const tabs = new Tabs();
  stop = $effect.root(() => takePictures(session, tabs));
  socket.play([
    recorded("small", 1)[0],
    ...recordedStep("small", 3),
    ...recorded("live_minipoc", liveStep("no plant")),
  ]);
  flushSync();
  expect(session.craft).toBe(null);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      scene: null,
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      oncards: () => {},
    },
  });
  flushSync();
  document
    .querySelector<HTMLElement>('[data-panel="tree"] [data-row="live/plant"]')!
    .click();
  flushSync();
  const panelCard = () =>
    document.querySelector('[data-panel="selection"]') as HTMLElement;
  const setup = () =>
    panelCard().querySelector("[data-setup-text]")?.textContent?.trim();
  const commands = () =>
    [...panelCard().querySelectorAll("[data-setup-command]")].map((each) =>
      each.textContent?.trim(),
    );
  expect(setup()).toBe(
    "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:",
  );
  expect(commands()).toEqual([
    "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd",
    "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>",
  ]);
  socket.play(recordedStep("live_minipoc", liveStep("no tap")));
  flushSync();
  expect(setup()).toBe(
    "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:",
  );
  expect(commands()).toEqual([
    "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>",
  ]);
});

test("the dock of the live desk: the Flight card and the time strip while a plant is known; the close of the card, and its row shows it again", () => {
  const sockets = fakeSockets();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const linked = new Session();
  linked.connect(link);
  sockets.made[0].open();
  mounted(undefined, "minipoc", linked);
  flushSync();
  const play = (name: Parameters<typeof liveStep>[0]) => {
    sockets.made[0].play(recordedStep("live_minipoc", liveStep(name)));
    flushSync();
  };
  const dock = () => document.querySelector(".dock-place");
  const flight = () =>
    [...(dock()?.querySelectorAll("[data-card] h2") ?? [])].find((h) =>
      h.textContent?.includes("Flight"),
    ) ?? null;
  const strip = () => dock()?.querySelector("[data-time-strip]") ?? null;
  // no tap: an empty dock
  expect(flight()).toBe(null);
  expect(strip()).toBe(null);
  play("no plant");
  expect(strip()).toBe(null);
  play("waiting");
  play("running");
  expect(flight()).not.toBe(null);
  expect(
    [...dock()!.querySelectorAll("[data-chart]")].map((c) =>
      c.getAttribute("data-chart"),
    ),
  ).toEqual(["down", "forward", "roll", "pitch"]);
  expect(strip()?.textContent).toContain("Pause");
  document
    .querySelector<HTMLButtonElement>('button[aria-label="Close Flight"]')!
    .click();
  flushSync();
  expect(flight()).toBe(null);
  expect(strip()).not.toBe(null);
  document
    .querySelector<HTMLElement>('[data-row="live/plots/flight"]')!
    .click();
  flushSync();
  expect(flight()).not.toBe(null);
  play("paused");
  expect(strip()?.textContent).toContain("Resume");
});
