import { expect, test } from "vitest";
import {
  LIVE_MINIPOC_STEPS,
  liveStep,
  recorded,
  recordedStep,
} from "#lib/testing/record.ts";

const BYTES = { f4: 4, f8: 8, u4: 4 } as const;

test("the record live_minipoc has one step for each name, and each frame the size of its entry", () => {
  const all = recorded("live_minipoc");
  expect(
    LIVE_MINIPOC_STEPS.map(
      (name) => recordedStep("live_minipoc", liveStep(name)).length,
    ).every((count) => count > 0),
  ).toBe(true);
  expect(recorded("live_minipoc", LIVE_MINIPOC_STEPS.length)).toHaveLength(
    all.length,
  );
  for (const { message, frames } of all) {
    expect(message.type.startsWith("live_")).toBe(true);
    const entries = "arrays" in message ? message.arrays : [];
    expect(frames.map((frame) => frame.byteLength)).toEqual(
      entries.map(
        (entry) =>
          entry.shape.reduce((a, b) => a * b, 1) *
          BYTES[entry.dtype as keyof typeof BYTES],
      ),
    );
  }
});

test("a step of the record live_minipoc starts with its state of the link", () => {
  const first = (name: (typeof LIVE_MINIPOC_STEPS)[number]) =>
    recordedStep("live_minipoc", liveStep(name))[0].message;
  expect(first("paused")).toMatchObject({ type: "live_link", state: "paused" });
  expect(first("stale")).toMatchObject({ type: "live_link", state: "stale" });
  expect(first("no tap")).toMatchObject({ type: "live_link", state: "no tap" });
  const replies = recorded("live_minipoc")
    .map(({ message }) => message)
    .filter((message) => message.type === "live_reply")
    .map((message) => message.action);
  expect(replies).toEqual(["pause", "step", "resume", "reset"]);
});
