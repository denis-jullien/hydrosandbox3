// The rules of the time strip (design 8.2, the column "The time strip", and 8.4).
import { describe, expect, test } from "vitest";
import type { LiveLinkState, LiveRunMessage } from "#lib/link/protocol.ts";
import { liveStep, recordedOf } from "#lib/testing/record.ts";
import {
  MANY_STEPS,
  MOST_STEPS,
  buttonsOf,
  periodSteps,
  stepChoices,
  stepsOf,
  stripShown,
  timeWords,
} from "./time_strip.ts";

const RUN = recordedOf("live_minipoc", "live_run", liveStep("running"));
const run = (change: Partial<LiveRunMessage> = {}): LiveRunMessage => ({
  ...RUN,
  ...change,
});
const ALL = { reset: true, pause: true, step: true };

describe("the buttons of each state of 8.2", () => {
  const cases: [LiveLinkState, string[]][] = [
    ["no tap", []],
    ["no plant", []],
    ["waiting", ["pause", "reset"]],
    ["running", ["pause", "reset"]],
    ["paused", ["resume", "step", "reset"]],
    ["faulted", ["reset"]],
    ["stale", []],
  ];
  for (const [state, shown] of cases)
    test(state, () => {
      const buttons = buttonsOf(state, run({ services: ALL }));
      expect(
        Object.entries(buttons)
          .filter(([, on]) => on)
          .map(([name]) => name),
      ).toEqual(shown);
    });

  test("a button shows only when the tap sees its service (8.4)", () => {
    expect(
      buttonsOf("paused", run({ services: { ...ALL, step: false } })),
    ).toEqual({ pause: false, resume: true, step: false, reset: true });
    expect(
      buttonsOf("running", run({ services: { ...ALL, pause: false } })),
    ).toEqual({ pause: false, resume: false, step: false, reset: true });
    expect(
      buttonsOf("faulted", run({ services: { ...ALL, reset: false } })),
    ).toEqual({ pause: false, resume: false, step: false, reset: false });
    // no run: no service is known
    expect(buttonsOf("running", null)).toEqual({
      pause: false,
      resume: false,
      step: false,
      reset: false,
    });
  });
});

test("the strip shows in waiting, running, paused and faulted, and while a command is not idle", () => {
  const states: LiveLinkState[] = [
    "no tap",
    "no plant",
    "waiting",
    "running",
    "paused",
    "faulted",
    "stale",
  ];
  expect(states.filter((state) => stripShown(state, "idle", false))).toEqual([
    "waiting",
    "running",
    "paused",
    "faulted",
  ]);
  // the reply "the link to the plant ended" comes at no tap: it shows its 3 s
  expect(stripShown("no tap", "failed", false)).toBe(true);
  expect(stripShown("stale", "pending", false)).toBe(true);
  // no strip while the link to the server is lost: no command can go
  expect(stripShown("running", "idle", true)).toBe(false);
  // but the failure of a command at the loss shows its 3 s
  expect(stripShown("running", "failed", true)).toBe(true);
});

describe("Step N (8.4)", () => {
  test("one controller period in steps: 4 at 20 ms and 5 ms", () => {
    expect(periodSteps(run())).toBe(4);
    expect(periodSteps(run({ controller_period_s: 0.01, dt_s: 0.005 }))).toBe(
      2,
    );
    // no period that is a count of 1 to 2000 steps
    expect(periodSteps(run({ controller_period_s: 0 }))).toBe(null);
    expect(periodSteps(run({ controller_period_s: 100, dt_s: 0.005 }))).toBe(
      null,
    );
    expect(periodSteps(run({ dt_s: 0 }))).toBe(null);
    expect(periodSteps(null)).toBe(null);
  });

  test("the choices: 1 step, one controller period, 200 steps", () => {
    expect(MANY_STEPS).toBe(200);
    expect(stepChoices(run())).toEqual([1, 4, 200]);
    // a period of one step, or of 200 steps, is not two times in the list
    expect(stepChoices(run({ controller_period_s: 0.005 }))).toEqual([1, 200]);
    expect(stepChoices(run({ controller_period_s: 1 }))).toEqual([1, 200]);
    expect(stepChoices(null)).toEqual([1, 200]);
  });

  test("a typed count is a whole number from 1 to 2000", () => {
    expect(MOST_STEPS).toBe(2000);
    expect(stepsOf("1")).toBe(1);
    expect(stepsOf(" 2000 ")).toBe(2000);
    expect(stepsOf("37")).toBe(37);
    for (const text of ["", "0", "2001", "1.5", "-3", "abc", "1e3", "4x"])
      expect(stepsOf(text), text).toBe(null);
  });
});

test("the time, the epoch and the measured real-time factor of the newest pose", () => {
  const pose = recordedOf("live_minipoc", "live_pose", liveStep("running"));
  expect(timeWords(pose, "running")).toEqual({
    time: "t 3.040 s",
    epoch: "epoch 0",
    realtime: "RT 1.00",
  });
  // RT only while running: a paused plant makes no sim time
  expect(timeWords(pose, "paused")?.realtime).toBe(null);
  expect(timeWords({ ...pose, realtime_measured: null }, "running")).toEqual({
    time: "t 3.040 s",
    epoch: "epoch 0",
    realtime: null,
  });
  expect(timeWords(null, "waiting")).toBe(null);
});
