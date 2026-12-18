// The time strip, mounted on a session that plays the recorded stream of a real tap: its
// buttons in each state (design 8.2), the step choices (8.4), a command and its reply.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Link } from "#lib/link/client.ts";
import type { LiveCommandMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import {
  liveStep,
  recorded,
  recordedStep,
  type LiveStep,
} from "#lib/testing/record.ts";
import { fakeSockets, type FakeSocket } from "#lib/testing/socket.ts";
import { RESULT_SHOWN_MS } from "./command.svelte.ts";
import TimeStrip from "./TimeStrip.svelte";

let strip: ReturnType<typeof mount> | null = null;
let link: Link | null = null;
beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  if (strip !== null) unmount(strip);
  strip = null;
  link?.close();
  link = null;
  document.body.innerHTML = "";
  vi.useRealTimers();
});

function mounted() {
  const sockets = fakeSockets();
  const session = new Session();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  session.connect(link);
  const socket: FakeSocket = sockets.made[0];
  socket.open();
  socket.play(recorded("minipoc"));
  strip = mount(TimeStrip, {
    target: document.body,
    props: {
      get live() {
        return session.live;
      },
      get command() {
        return session.command;
      },
      get lost() {
        return session.lost;
      },
    },
  });
  flushSync();
  const play = (step: LiveStep) => {
    socket.play(recordedStep("live_minipoc", liveStep(step)));
    flushSync();
  };
  /** The live commands that the page sent. */
  const commands = () =>
    socket.sent
      .map((text) => JSON.parse(text) as { type: string })
      .filter((m): m is LiveCommandMessage => m.type === "live_command");
  return { session, socket, play, commands };
}

const area = () => document.querySelector("[data-time-strip]");
const names = () =>
  [
    ...document.querySelectorAll<HTMLButtonElement>(
      "[data-time-strip] [data-command]",
    ),
  ].map((button) => button.textContent?.trim());
const button = (name: string) =>
  [
    ...document.querySelectorAll<HTMLButtonElement>("[data-time-strip] button"),
  ].find(
    (b) => (b.getAttribute("aria-label") ?? b.textContent?.trim()) === name,
  );

test("no strip with no tap and with no plant; the buttons of waiting, running, paused (8.2)", () => {
  const { play } = mounted();
  expect(area()).toBe(null);
  play("no plant");
  expect(area()).toBe(null);
  play("waiting");
  expect(names()).toEqual(["Pause", "Reset"]);
  play("running");
  expect(names()).toEqual(["Pause", "Reset"]);
  expect(area()?.textContent).toContain("t 3.040 s");
  expect(area()?.textContent).toContain("epoch 0");
  expect(area()?.textContent).toContain("RT 1.00");
  play("paused");
  // Resume and Step only while paused; Step shows its count: one controller period
  expect(names()).toEqual(["Resume", "Step 4", "Reset"]);
  expect(area()?.textContent).toContain("t 3.045 s");
  play("step 4");
  play("resumed");
  // resumed with no step yet: the tap says waiting
  expect(names()).toEqual(["Pause", "Reset"]);
  play("running again");
  play("reset");
  play("waiting in epoch 1");
  expect(area()?.textContent).toContain("epoch 1");
  play("running in epoch 1");
  play("stale");
  expect(area()).toBe(null);
});

test("a button shows only when the run has its service", () => {
  const { session, play } = mounted();
  play("no plant");
  play("waiting");
  play("running");
  play("paused");
  const run = session.live.run!;
  session.live.take(
    { ...run, services: { reset: true, pause: true, step: false } },
    {},
  );
  flushSync();
  expect(names()).toEqual(["Resume", "Reset"]);
  session.live.take(
    { ...run, services: { reset: false, pause: false, step: true } },
    {},
  );
  flushSync();
  expect(names()).toEqual(["Step 4"]);
});

test("the step choices: 1, one controller period, 200, and a typed count from 1 to 2000", () => {
  const { play, commands } = mounted();
  for (const step of ["no plant", "waiting", "running", "paused"] as const)
    play(step);
  const choose = (name: string) => {
    button("Step count")!.click();
    flushSync();
    const option = [
      ...document.querySelectorAll<HTMLButtonElement>("[data-step-choice]"),
    ].find((b) => b.textContent?.trim().startsWith(name));
    expect(option, name).toBeDefined();
    option!.click();
    flushSync();
  };
  expect(
    (() => {
      button("Step count")!.click();
      flushSync();
      return [
        ...document.querySelectorAll<HTMLButtonElement>("[data-step-choice]"),
      ].map((b) => b.textContent?.trim().replace(/\s+/g, " "));
    })(),
  ).toEqual(["1 step", "4 steps: one controller period", "200 steps"]);
  button("Step count")!.click();
  flushSync();

  choose("200 steps");
  expect(names()).toEqual(["Resume", "Step 200", "Reset"]);
  choose("1 step");
  expect(names()).toEqual(["Resume", "Step 1", "Reset"]);

  // the typed count
  button("Step count")!.click();
  flushSync();
  const input = document.querySelector<HTMLInputElement>(
    'input[aria-label="Steps, from 1 to 2000"]',
  )!;
  const type = (text: string) => {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    flushSync();
  };
  type("2001");
  expect(document.querySelector("[data-steps-error]")?.textContent).toContain(
    "a whole number from 1 to 2000",
  );
  expect(names()).toEqual(["Resume", "Step 1", "Reset"]);
  type("37");
  expect(document.querySelector("[data-steps-error]")).toBe(null);
  input.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  flushSync();
  expect(names()).toEqual(["Resume", "Step 37", "Reset"]);

  button("Step 37")!.click();
  flushSync();
  expect(commands()).toEqual([
    { type: "live_command", id: 1, action: "step", steps: 37 },
  ]);
});

test("a pending command disables the strip and says what waits; the reply shows for 3 s", () => {
  const { session, play, commands, socket } = mounted();
  for (const step of ["no plant", "waiting", "running"] as const) play(step);
  button("Pause")!.click();
  flushSync();
  expect(commands()).toEqual([
    { type: "live_command", id: 1, action: "pause", steps: null },
  ]);
  for (const b of document.querySelectorAll<HTMLButtonElement>(
    "[data-time-strip] [data-command]",
  ))
    expect(b.disabled, b.textContent ?? "").toBe(true);
  expect(
    document.querySelector("[data-command-line]")?.textContent?.trim(),
  ).toBe("Pause: waits for the reply");
  // the recorded step "paused" has the reply with id 1
  play("paused");
  expect(session.command.state).toBe("done");
  expect(
    document.querySelector("[data-command-line]")?.textContent?.trim(),
  ).toBe("Pause: paused");
  expect(names()).toEqual(["Resume", "Step 4", "Reset"]);
  vi.advanceTimersByTime(RESULT_SHOWN_MS);
  flushSync();
  expect(document.querySelector("[data-command-line]")).toBe(null);

  // a failure shows the text of the server
  button("Reset")!.click();
  flushSync();
  socket.frame(
    JSON.stringify({
      type: "live_reply",
      id: 2,
      action: "reset",
      success: false,
      message: "no reply in 10 s",
      t_s: 0,
    }),
  );
  flushSync();
  const line = document.querySelector("[data-command-line]");
  expect(line?.textContent?.trim()).toBe("Reset: no reply in 10 s");
  expect(line?.hasAttribute("data-failed")).toBe(true);
});

test("the link to the server ends while a command is pending: the line says so, with no button", () => {
  const { play, socket } = mounted();
  for (const step of ["no plant", "waiting", "running"] as const) play(step);
  button("Pause")!.click();
  flushSync();
  socket.close();
  flushSync();
  expect(names()).toEqual([]);
  expect(
    document.querySelector("[data-command-line]")?.textContent?.trim(),
  ).toBe("Pause: the link to the studio server ended: no reply came");
  vi.advanceTimersByTime(RESULT_SHOWN_MS);
  flushSync();
  expect(area()).toBe(null);
});

test("each command has its own slot at a fixed place in running, in paused and with a result line; the status region is always there (final review P1)", () => {
  const { play } = mounted();
  const ORDER = ["pause", "resume", "step", "reset", "time", "status"];
  const slots = () =>
    [...area()!.children].map((each) => each.getAttribute("data-strip-slot"));
  /** The place of the slot of the button `name` among the children of the strip. */
  const placeOf = (name: string) =>
    [...area()!.children].indexOf(button(name)!.closest("[data-strip-slot]")!);
  const statusRegion = () => area()!.querySelector('[role="status"]');
  for (const step of ["no plant", "waiting", "running"] as const) play(step);
  expect(slots()).toEqual(ORDER);
  expect([placeOf("Pause"), placeOf("Reset")]).toEqual([0, 3]);
  expect(statusRegion()?.getAttribute("data-strip-slot")).toBe("status");
  expect(statusRegion()?.textContent?.trim()).toBe("");
  // each slot holds a hidden copy of its longest label: its width does not depend on the state
  expect(
    [
      ...area()!.querySelectorAll('[data-strip-slot] > [aria-hidden="true"]'),
    ].map((each) => each.textContent?.replace(/\s+/g, " ").trim()),
  ).toEqual(["Pause", "Resume", "Step 2000", "Reset"]);
  play("paused");
  expect(slots()).toEqual(ORDER);
  expect([placeOf("Resume"), placeOf("Step 4"), placeOf("Reset")]).toEqual([
    1, 2, 3,
  ]);
  // the place of Pause is empty while paused: a second click there hits no button
  expect(area()!.querySelector('[data-strip-slot="pause"] button')).toBe(null);
  button("Resume")!.click();
  flushSync();
  expect(slots()).toEqual(ORDER);
  expect(placeOf("Reset")).toBe(3);
  expect(statusRegion()?.querySelector("[data-command-line]")).not.toBe(null);
});
