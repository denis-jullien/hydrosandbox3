// The shell of the page, mounted with no 3-D view: each card shows the state of the work
// (state/work.svelte.ts) and the scene of the craft.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import type {
  CraftMessage,
  SceneMessage,
  SessionMessage,
} from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { Work } from "#lib/state/work.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { craftScene } from "#lib/view/sets.ts";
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

/** Mount the shell on the record `cat` with its first craft; the page takes each craft as
 *  +page.svelte does (`work.take`). */
function mounted() {
  const session = new Session();
  session.receive(sessionMessage, {});
  session.receive(craft, {});
  const work = new Work();
  work.take(craft);
  shell = mount(Workbench, {
    target: document.body,
    props: {
      session,
      work,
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
  return { session, work };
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
  work.selection.select(["front_foil"], "tree");
  work.filter = "fro";
  flushSync();
  expect(panel()).toContain("front_foil");
  expect(filter()).toBe("fro");
  work.selection.clear();
  flushSync();
  expect(document.querySelector('[data-panel="selection"]')).toBe(null);
});

test("the card of a part shows the jobs of its thing", () => {
  const { session, work } = mounted();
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
  work.selection.select(["rudder_stbd"], "tree");
  flushSync();
  expect(jobs()).toContain("measure rudder_stbd");
  // a part with no job: none
  work.selection.select(["elevator_stbd"], "tree");
  flushSync();
  expect(jobs()).toBe("");
});

test("the cards read the scene of the craft: the pivot of a frame in body axes; what a servo drives", () => {
  const { session, work } = mounted();
  session.receive(sceneMessage, {});
  const computed = () =>
    document.querySelector('[data-group="computed"]')?.textContent ?? "";
  work.selection.select(["frames.yaw_port"], "tree");
  flushSync();
  expect(computed()).toContain("pivot x, y, z (m, body axes)");
  expect(computed()).toContain("-0.766815");
  // a servo drives the frame of its joint: a link to its row
  work.selection.select(["yaw_port"], "tree");
  flushSync();
  const drives = document.querySelector('[data-group="drives"]');
  expect(
    drives?.querySelector("[data-drives]")?.getAttribute("data-drives"),
  ).toBe("yaw_port");
});
