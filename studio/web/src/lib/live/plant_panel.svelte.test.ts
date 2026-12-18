// The Plant panel in each state of the link (design 6.4 "What the person sees", 8.3): the note
// of the server first, then the words of the design, verbatim, with the commands to copy, where
// the case of 6.4 has them; the angles outside their travel; the word of a lost link.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import type { LiveLinkMessage, LiveLinkState } from "#lib/link/protocol.ts";
import { PanelState } from "#lib/panels/panel_state.svelte.ts";
import { liveStep, recorded, recordedOf } from "#lib/testing/record.ts";
import PlantPanel from "./PlantPanel.svelte";
import { LiveState } from "./state.svelte.ts";

let panel: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (panel !== null) unmount(panel);
  panel = null;
  document.body.innerHTML = "";
});

const NO_TAP =
  "No tap. Start the studio with hs studio --live <craft file>, or start the tap by hand:";
const MANUAL =
  "pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>";
const NO_PLANT =
  "The tap is linked. No plant is on the ROS graph. Start the zenoh router and the loop:";
const ROUTER = "pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd";
const LOOP =
  "pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>";

function linked(state: LiveLinkState, note: string | null): LiveLinkMessage {
  return { type: "live_link", state, note, since_s: 0, source: null, t_s: 0 };
}

function shown(live: LiveState, lost = false): HTMLElement {
  panel = mount(PlantPanel, {
    target: document.body,
    props: { live, tree: [], groupState: new PanelState(), lost },
  });
  flushSync();
  return document.body;
}

const textOf = (body: HTMLElement) =>
  body.querySelector("[data-setup-text]")?.textContent?.trim() ?? null;
const commandsOf = (body: HTMLElement) =>
  [...body.querySelectorAll("[data-setup-command]")].map((each) =>
    each.textContent?.trim(),
  );
const noteOf = (body: HTMLElement) =>
  body.querySelector("[data-live-note]")?.textContent?.trim() ?? null;

test("no link message yet (no tap): the words of 6.4 and the manual command, no note, no button", () => {
  const body = shown(new LiveState());
  expect(textOf(body)).toBe(NO_TAP);
  expect(commandsOf(body)).toEqual([MANUAL]);
  expect(noteOf(body)).toBe(null);
  expect(body.querySelectorAll("button")).toHaveLength(0);
});

test("no tap during the start and after a failed check: the note only, first, not the general words (6.4 bullets 2 and 4)", () => {
  for (const note of [
    "The tap starts (log: /run/user/1000/hydrosandbox/tap-123.log)",
    "hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then start the studio again.",
  ]) {
    const live = new LiveState();
    live.take(linked("no tap", note), {});
    const body = shown(live);
    expect(noteOf(body)).toBe(note);
    expect(body.textContent!.split(note)).toHaveLength(2);
    expect(textOf(body)).toBe(null);
    expect(commandsOf(body)).toEqual([]);
    expect(body.textContent).not.toContain("No tap.");
    // the note is in the text colour, not the quiet colour of a note after the state
    expect(
      body.querySelector("[data-live-note]")!.classList.contains("live-note"),
    ).toBe(false);
    unmount(panel!);
    panel = null;
  }
});

test("no tap after the tap ended: the note first, then the manual command to copy (6.4 bullet 4)", () => {
  const note =
    "the tap ended (exit code 1): Traceback (most recent call last):";
  const live = new LiveState();
  live.take(linked("no tap", note), {});
  const body = shown(live);
  expect(noteOf(body)).toBe(note);
  expect(textOf(body)).toBe("Start the tap by hand:");
  expect(commandsOf(body)).toEqual([MANUAL]);
  const shownNote = body.querySelector("[data-live-note]")!;
  const command = body.querySelector("[data-setup-command]")!;
  expect(
    shownNote.compareDocumentPosition(command) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(body.textContent).not.toContain("No tap.");
});

test("no plant (the recorded stream): the words of 6.4 and the two commands of ros/README.md, no rows, no button", () => {
  const live = new LiveState();
  for (const { message } of recorded("live_minipoc", liveStep("no plant")))
    if (message.type.startsWith("live_"))
      live.take(message as Parameters<LiveState["take"]>[0], {});
  expect(live.state).toBe("no plant");
  const body = shown(live);
  expect(textOf(body)).toBe(NO_PLANT);
  expect(commandsOf(body)).toEqual([ROUTER, LOOP]);
  expect(body.querySelectorAll("[data-setup-command] code").length).toBe(2);
  // a command to copy is not a command of the time strip (e2e selectors)
  expect(body.querySelectorAll("[data-command]")).toHaveLength(0);
  expect(body.querySelector('[data-group="values"]')).toBe(null);
  expect(body.querySelectorAll("button")).toHaveLength(0);
});

test("running: no words of 6.4 and no command", () => {
  const live = new LiveState();
  live.take(linked("running", null), {});
  const body = shown(live);
  expect(textOf(body)).toBe(null);
  expect(commandsOf(body)).toEqual([]);
  expect(body.textContent).not.toContain("No tap.");
  expect(body.textContent).not.toContain("No plant is on the ROS graph");
});

test("the angles outside their travel show under the state of a known plant, with the fault colour", () => {
  const live = new LiveState();
  live.take(linked("running", null), {});
  const pose = recordedOf("live_minipoc", "live_pose", liveStep("running"));
  live.take({ ...pose, outside: ["elevator_stbd.angle", "rudder.angle"] }, {});
  const body = shown(live);
  expect(body.querySelector("[data-live-outside]")?.textContent?.trim()).toBe(
    "outside travel: elevator_stbd.angle, rudder.angle",
  );
  unmount(panel!);
  live.take({ ...pose, outside: [] }, {});
  shown(live);
  expect(document.body.querySelector("[data-live-outside]")).toBe(null);
});

test("with the link to the server lost, the state says no link beside it: it is the last state that came", () => {
  const live = new LiveState();
  live.take(linked("running", null), {});
  const body = shown(live, true);
  expect(body.querySelector("[data-live-state]")?.textContent).toContain(
    "running",
  );
  expect(body.querySelector("[data-live-lost]")?.textContent?.trim()).toBe(
    "· no link",
  );
  unmount(panel!);
  shown(live, false);
  expect(document.body.querySelector("[data-live-lost]")).toBe(null);
});
