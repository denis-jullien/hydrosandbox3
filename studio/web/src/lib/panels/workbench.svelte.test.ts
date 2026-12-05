// The shell of the page, mounted with no 3-D view: each card shows the state of the work
// (state/work.svelte.ts) and the scene of the craft.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import { Session } from "#lib/link/session.svelte.ts";
import { takePictures, Work } from "#lib/state/work.svelte.ts";
import { recorded, recordedOf, recordedStep } from "#lib/testing/record.ts";
import { craftScene } from "#lib/view/sets.ts";
import Workbench from "./Workbench.svelte";

let shell: ReturnType<typeof mount> | null = null;
let stop: (() => void) | null = null;
afterEach(() => {
  if (shell !== null) unmount(shell);
  shell = null;
  stop?.();
  stop = null;
  document.body.innerHTML = "";
});

/** Mount the shell on the first `upTo` steps of the small record; the page takes each picture
 *  as +page.svelte does (`takePictures`). */
function mounted(upTo = 1) {
  const session = new Session();
  const work = new Work();
  stop = $effect.root(() => takePictures(session, work));
  for (const { message } of recorded("small", upTo))
    session.receive(message, {});
  flushSync();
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

test("the card of a frame, a part and a flap: the rows of the worker, and no group that the page computes", () => {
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
  expect(card().querySelector('[data-group="computed"]')).toBe(null);
  work.selection.select(["wing"], "tree");
  flushSync();
  expect(card().querySelector('[data-group="computed"]')).toBe(null);
  work.selection.selectTarget(
    { things: ["flaps.flap"], inside: "flaps.flap" },
    "tree",
  );
  flushSync();
  expect(values()["place on the span"]).toBe("0.6 to 1 of the span");
  expect(card().querySelector('[data-group="computed"]')).toBe(null);
});
