// The Plant panel in each state of the link (design 6.4 "What the person sees", 8.3): the words
// of the design, verbatim, with the commands to copy and the note of the server below them.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, test } from "vitest";
import type { LiveLinkMessage, LiveLinkState } from "#lib/link/protocol.ts";
import { PanelState } from "#lib/panels/panel_state.svelte.ts";
import { liveStep, recorded } from "#lib/testing/record.ts";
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

function shown(live: LiveState): HTMLElement {
  panel = mount(PlantPanel, {
    target: document.body,
    props: { live, tree: [], groupState: new PanelState() },
  });
  flushSync();
  return document.body;
}

const textOf = (body: HTMLElement) =>
  body.querySelector("[data-setup-text]")?.textContent?.trim() ?? null;
const commandsOf = (body: HTMLElement) =>
  [...body.querySelectorAll("[data-command]")].map((each) =>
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

test("no tap with a note of the server: the note shows one time, below the words and the command", () => {
  for (const note of [
    "The tap starts (log: /run/user/1000/hydrosandbox/tap-123.log)",
    "hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then start the studio again.",
    "the tap ended (exit code 1): Traceback (most recent call last):",
  ]) {
    const live = new LiveState();
    live.take(linked("no tap", note), {});
    const body = shown(live);
    expect(textOf(body)).toBe(NO_TAP);
    expect(commandsOf(body)).toEqual([MANUAL]);
    expect(noteOf(body)).toBe(note);
    expect(body.textContent!.split(note)).toHaveLength(2);
    // the note comes after the command
    const command = body.querySelector("[data-command]")!;
    const shownNote = body.querySelector("[data-live-note]")!;
    expect(
      command.compareDocumentPosition(shownNote) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    unmount(panel!);
    panel = null;
  }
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
  expect(
    body.querySelectorAll("[data-command] code, code[data-command]").length,
  ).toBeGreaterThan(0);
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
