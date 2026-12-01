// The shell of the page with two tabs, mounted with no 3-D view: each card shows the state of
// the active tab, also after a change of tab and back. A reader that kept the state of the first
// tab (a reference taken at the mount) fails here, and so does a text card that is not made
// again for each tab (the `{#key tab}` of Workbench.svelte). Then the tabs and the text: a
// fault of the text goes to the tab of its file, a tab whose piece the text has not now keeps
// its place with one line in its tree, and the foot line says one time which tab closed.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test, vi } from "vitest";
import type {
  CraftMessage,
  SceneMessage,
  SessionMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Tabs } from "#lib/state/tabs.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { sceneOfTab } from "#lib/view/tab_scene.ts";
import Workbench from "./Workbench.svelte";

const messages = recorded().map((r) => r.message);
const sessionMessage = messages.find(
  (m): m is SessionMessage => m.type === "session",
)!;
const craft = messages.filter((m): m is CraftMessage => m.type === "craft")[0];
const sceneMessage = messages.find(
  (m): m is SceneMessage => m.type === "scene",
)!;

let shell: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (shell !== null) unmount(shell);
  shell = null;
  document.body.innerHTML = "";
});

/** What the cards show now: the words of the panel card, the text of the tree filter, and
 *  the open file of the text card (null: no text card). */
function shown(): {
  panel: string;
  filter: string;
  file: string | null;
} {
  const panel = document.querySelector('[data-panel="selection"]');
  const filter = document.querySelector<HTMLInputElement>(
    'input[aria-label="Filter the tree"]',
  );
  const card = document.querySelector('[data-panel="text"]');
  const file = card?.querySelector('[role="tab"][aria-selected="true"]');
  return {
    panel: panel?.textContent ?? "",
    filter: filter?.value ?? "",
    file: card === null ? null : (file?.textContent?.trim() ?? ""),
  };
}

test("each card shows the active tab: the panel, the tree filter and the open file of the text card follow a change of tab and back", async () => {
  const session = new Session();
  session.receive(sessionMessage, {});
  session.receive(craft, {});
  const tabs = new Tabs();
  tabs.take(craft);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      // the one place of the page that decides the scene of the active tab (+page.svelte)
      get scene() {
        return sceneOfTab(session.scene, session.craft, tabs.active.use);
      },
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      ontext: () => {},
      oncards: () => {},
    },
  });
  // the craft tab: front_foil (in cat.yaml), a filter, the text card open
  const first = tabs.active;
  first.selection.select(["front_foil"], "tree");
  first.filter = "fro";
  first.text.goToSelected();
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("cat.yaml"));
  expect(shown().panel).toContain("front_foil");
  expect(shown().filter).toBe("fro");
  // a second tab: the rudder of the piece (in aft.yaml), no filter, its own text card
  const second = tabs.open("aft");
  second.selection.select(["piece.aft.rudder"], "tree");
  second.text.goToSelected();
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("aft.yaml"));
  expect(shown().panel).toContain("rudder");
  expect(shown().panel).toContain("In the craft");
  expect(shown().panel).not.toContain("front_foil");
  expect(shown().filter).toBe("");
  // back to the craft tab, and again to the second
  tabs.go("craft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("cat.yaml"));
  expect(shown().panel).toContain("front_foil");
  expect(shown().filter).toBe("fro");
  tabs.go("piece:aft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("aft.yaml"));
  expect(shown().panel).toContain("In the craft");
  // a tab with its text card closed shows no text card
  second.text.close();
  flushSync();
  expect(shown().file).toBe(null);
  tabs.go("craft");
  flushSync();
  await vi.waitFor(() => expect(shown().file).toBe("cat.yaml"));
});

/** Mount the shell on the record `cat` with its first craft; the page takes each craft as
 *  +page.svelte does (`tabs.take`). */
function mounted() {
  const session = new Session();
  session.receive(sessionMessage, {});
  session.receive(craft, {});
  const tabs = new Tabs();
  tabs.take(craft);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      // the one place of the page that decides the scene of the active tab (+page.svelte)
      get scene() {
        return sceneOfTab(session.scene, session.craft, tabs.active.use);
      },
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      ontext: () => {},
      oncards: () => {},
    },
  });
  /** A new craft message, as the page takes it. */
  const send = (next: CraftMessage) => {
    session.receive(next, {});
    tabs.take(next);
    flushSync();
  };
  return { session, tabs, send };
}

/** An error of the text in `file`. */
const errorIn = (file: string): CraftMessage["errors"][number] => ({
  kind: "yaml",
  message: `a test error in ${file}`,
  file,
  line: 2,
  column: 1,
  path: [],
  group: null,
});

const tree = () =>
  document.querySelector('[data-panel="tree"]')?.textContent ?? "";
const foot = () =>
  document.querySelector('[data-area="foot"]')?.textContent ?? "";

test("a fault of the text goes to the craft tab when its file is not of the active piece tab, to the piece tab when it is; a fix clears it in each tab", () => {
  const { tabs, send } = mounted();
  const aft = tabs.open("aft");
  const home = tabs.list[0];
  flushSync();
  // an error in the top file: the craft tab gets it; the piece tab stays active, with no fault
  send({ ...craft, generation: 90, errors: [errorIn("cat.yaml")] });
  expect(tabs.active).toBe(aft);
  expect(home.text.fault?.file).toBe("cat.yaml");
  expect(home.text.open).toBe(true);
  expect(aft.text.fault).toBe(null);
  // the tree card of the piece tab says it, as a link to the craft tab
  expect(tree()).toContain("The text has an error: see the craft tab.");
  // an error in a file of the piece: the piece tab gets it
  send({ ...craft, generation: 91, errors: [errorIn("aft.yaml")] });
  expect(aft.text.fault?.file).toBe("aft.yaml");
  // the text is fixed: no tab keeps a fault (also the tab that is not active)
  send({ ...craft, generation: 92, errors: [] });
  expect(aft.text.fault).toBe(null);
  expect(home.text.fault).toBe(null);
});

test("a text with an error and no piece keeps the tab with one line in its tree; a text with no error and no piece closes it and the foot line says it one time", () => {
  const { session, tabs, send } = mounted();
  session.receive(sceneMessage, {});
  tabs.open("aft");
  flushSync();
  const viewLine = "The view of a piece needs a craft that builds.";
  expect(tree()).toContain("PIECE aft");
  expect(document.body.textContent).not.toContain(viewLine);
  send({ ...craft, generation: 93, errors: [errorIn("cat.yaml")], pieces: [] });
  expect(tabs.active.use).toBe("aft");
  expect(tree()).toContain("The piece 'aft' is not in the craft now.");
  // the scene is there, the piece is not: the view of the tab says that it needs a craft
  expect(session.scene).not.toBe(null);
  expect(document.body.textContent).toContain(viewLine);
  expect(tree()).not.toContain("PIECE aft");
  // its text card has no file: no file of the top shows in a piece tab
  tabs.active.text.goToSelected();
  flushSync();
  const card = document.querySelector('[data-panel="text"]');
  expect(card).not.toBe(null);
  expect(card!.querySelectorAll('[role="tab"]')).toHaveLength(0);
  send({
    ...craft,
    generation: 94,
    pieces: craft.pieces.filter((p) => p.use !== "aft"),
  });
  expect(tabs.active.use).toBe(null);
  expect(foot()).toContain("the piece 'aft' is no longer in the craft");
  // an act of the person: the words go
  tabs.active.selection.select(["front_foil"], "tree");
  flushSync();
  expect(foot()).not.toContain("no longer in the craft");
});

test("in a piece tab the card of a part shows the jobs of its copy as written (M5 of the final review)", () => {
  const { session, tabs } = mounted();
  session.receive(
    {
      type: "job",
      t_s: 0,
      id: 2,
      name: "measure rudder_stbd and rudder_port against their source",
      state: "running",
      fraction: null,
      message: null,
      thing: "rudder_stbd",
      things: ["rudder_stbd", "rudder_port"],
    },
    {},
  );
  const jobs = () =>
    document.querySelector('[data-panel="selection"] [data-job="2"]')
      ?.textContent ?? "";
  tabs.active.selection.select(["rudder_stbd"], "tree");
  flushSync();
  expect(jobs()).toContain("measure rudder_stbd");
  const aft = tabs.open("aft");
  aft.selection.select(["piece.aft.rudder"], "tree");
  flushSync();
  expect(jobs()).toContain("measure rudder_stbd");
  // a part of the piece with no job: none
  aft.selection.select(["piece.aft.elevator"], "tree");
  flushSync();
  expect(jobs()).toBe("");
});

test("a piece tab of a craft that builds and whose mesh failed says that the view needs a mesh that is good, not a craft that builds (M9 of the final review)", () => {
  const { session, tabs, send } = mounted();
  session.receive(sceneMessage, {});
  tabs.open("aft");
  flushSync();
  const failure: CraftMessage["errors"][number] = {
    kind: "MeshError",
    message: "a test failure of the mesh",
    file: null,
    line: null,
    column: null,
    path: [],
    group: "mesh",
  };
  const meshFailed = (nodes: TreeNode[]): TreeNode[] =>
    nodes.map((n) => ({
      ...n,
      ...(n.id === "mesh" ? { state: "error" as const, error: 0 } : {}),
      children: meshFailed(n.children),
    }));
  send({
    ...craft,
    generation: 95,
    errors: [failure],
    tree: meshFailed(craft.tree),
  });
  expect(session.scene).toBe(null); // the server sends no scene for a mesh that failed
  expect(tabs.active.use).toBe("aft");
  expect(document.body.textContent).toContain(
    "The view of a piece needs a mesh that is good.",
  );
  expect(document.body.textContent).not.toContain("needs a craft that builds");
  // a craft that does not build: the words of the build
  send({ ...craft, generation: 96, vessel: null, errors: [failure] });
  expect(document.body.textContent).toContain(
    "The view of a piece needs a craft that builds.",
  );
});

test("the cards read the scene of the active tab at each change of tab: the pivot of a frame in body axes in the craft tab, in the axes of the piece in the piece tab; what a servo of the piece drives", async () => {
  const session = new Session();
  session.receive(sessionMessage, {});
  session.receive(craft, {});
  session.receive(sceneMessage, {});
  const tabs = new Tabs();
  tabs.take(craft);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      tabs,
      get scene() {
        return sceneOfTab(session.scene, session.craft, tabs.active.use);
      },
      ortho: false,
      cardsShown: true,
      grid: null,
      onfit: () => {},
      onpreset: () => {},
      oncamera: () => {},
      onfitthings: () => {},
      ontext: () => {},
      oncards: () => {},
    },
  });
  const computed = () =>
    document.querySelector('[data-group="computed"]')?.textContent ?? "";
  tabs.active.selection.select(["frames.yaw_port"], "tree");
  flushSync();
  expect(computed()).toContain("pivot x, y, z (m, body axes)");
  const piece = tabs.open("aft");
  piece.selection.select(["piece.aft.frames.yaw"], "tree");
  flushSync();
  expect(computed()).toContain("pivot x, y, z (m, axes of the piece)");
  expect(computed()).toContain("-0.001815, 0, 0");
  expect(computed()).not.toContain("body axes");
  tabs.go("craft");
  flushSync();
  expect(computed()).toContain("pivot x, y, z (m, body axes)");
  expect(computed()).toContain("-0.766815");
  tabs.go("piece:aft");
  flushSync();
  expect(computed()).toContain("axes of the piece");
  // a servo of the piece drives the frame of the piece: a link to its row
  piece.selection.select(["piece.aft.yaw"], "tree");
  flushSync();
  const drives = document.querySelector('[data-group="drives"]');
  expect(
    drives?.querySelector("[data-drives]")?.getAttribute("data-drives"),
  ).toBe("yaw");
});
