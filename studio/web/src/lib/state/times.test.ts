import { expect, test } from "vitest";
import { Session } from "#lib/link/session.svelte.ts";
import type { Arrays, ServerMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { OpenTimes } from "./times.ts";

/** The arrays of a recorded message, by their names. */
function arraysOf(message: ServerMessage, frames: ArrayBuffer[]): Arrays {
  const entries = "arrays" in message ? message.arrays : [];
  return Object.fromEntries(
    entries.map((entry, k) => [
      entry.name,
      entry.dtype === "f4"
        ? new Float32Array(frames[k])
        : new Uint32Array(frames[k]),
    ]),
  );
}

test("the marks of the open of the recorded session, each set one time", () => {
  const times = new OpenTimes();
  const session = new Session();
  const record = recorded();
  let now = 100;
  let completeAt: number | null = null;
  for (const { message, frames } of record) {
    now += 10;
    times.message(message, now);
    session.receive(message, arraysOf(message, frames));
    times.applied(session, now);
    if (completeAt === null && times.complete !== null) completeAt = now;
    times.frame(now + 1);
  }
  const at = (type: string) =>
    110 + 10 * record.findIndex(({ message }) => message.type === type);
  const lastOf = (type: string) =>
    110 + 10 * record.findLastIndex(({ message }) => message.type === type);
  expect(times.firstMessage).toBe(110);
  expect(times.scene).toBe(at("scene"));
  expect(Object.keys(times.parts)).toHaveLength(7);
  expect(times.lastPart).toBe(lastOf("part"));
  expect(Object.keys(times.references)).toEqual(["planform"]);
  expect(times.references.planform).toBe(at("reference"));
  // all parts and the one reference: complete at the later of the two, the frame after it
  expect(completeAt).toBe(Math.max(lastOf("part"), at("reference")));
  expect(times.firstFrame).toBe(completeAt! + 1);
  expect(times.lastFrame).toBe(now + 1);
  // the first craft has a waiting check (the reference is read in a job); the last has none
  expect(times.noWaiting).toBe(lastOf("craft"));
  expect(times.noWaiting).toBeGreaterThan(at("craft"));
  expect(times.server).toHaveLength(record.length);
  expect(times.server[0]).toEqual({
    type: "session",
    name: null,
    t_s: record[0].message.t_s,
    at_ms: 110,
  });
  // a second open (a new link) changes no mark
  const first = JSON.stringify(times);
  times.message(record[0].message, 9000);
  times.frame(9001);
  expect(times.firstMessage).toBe(110);
  expect(times.firstFrame).toBe(completeAt! + 1);
  expect(JSON.parse(JSON.stringify(times)).scene).toBe(JSON.parse(first).scene);
});

test("no frame counts before the view is complete", () => {
  const times = new OpenTimes();
  times.frame(5);
  expect(times.firstFrame).toBe(null);
  expect(times.lastFrame).toBe(5);
  times.applied(new Session(), 6); // no scene yet
  expect(times.complete).toBe(null);
});
