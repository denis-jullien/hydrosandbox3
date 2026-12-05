import { expect, test } from "vitest";
import { Session } from "#lib/link/session.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import type { JobMessage, JobState } from "#lib/link/protocol.ts";
import { JobEnds, LEAVE_MS } from "./jobs.ts";

const job = (id: number, state: JobState, name = `job ${id}`): JobMessage => ({
  type: "job",
  t_s: 0,
  id,
  picture: 1,
  name,
  thing: null,
  things: [],
  state,
  fraction: null,
  message: state === "failed" ? "a fault" : null,
});

test("a done job leaves the strip after its time; a running job stays", () => {
  const ends = new JobEnds();
  const jobs = [job(1, "done"), job(2, "running"), job(3, "stopped")];
  ends.see(jobs, 1000);
  expect(ends.shown(jobs, 1000).map((j) => j.id)).toEqual([1, 2, 3]);
  expect(ends.nextLeave(jobs, 1000)).toBe(1000 + LEAVE_MS);
  expect(ends.shown(jobs, 1000 + LEAVE_MS).map((j) => j.id)).toEqual([2]);
  expect(ends.nextLeave(jobs, 1000 + LEAVE_MS)).toBe(null);
  // seen again (a new link sends the same jobs): the first end time stays
  ends.see(jobs, 9000);
  expect(ends.shown(jobs, 9000).map((j) => j.id)).toEqual([2]);
});

test("a failed job stays until the person clears it", () => {
  const ends = new JobEnds();
  const jobs = [job(1, "failed")];
  ends.see(jobs, 0);
  expect(ends.shown(jobs, 60_000)).toHaveLength(1);
  ends.clear(jobs[0]);
  expect(ends.shown(jobs, 60_000)).toHaveLength(0);
});

test("a new job with the key of an old one starts again", () => {
  const ends = new JobEnds();
  ends.see([job(1, "done")], 0);
  ends.see([job(1, "waiting")], 10_000); // a new server: job 1 again
  expect(ends.shown([job(1, "waiting")], 10_000)).toHaveLength(1);
  ends.see([job(1, "done")], 11_000);
  expect(ends.shown([job(1, "done")], 12_000)).toHaveLength(1);
  expect(ends.shown([job(1, "done")], 11_000 + LEAVE_MS)).toHaveLength(0);
});

test("the card shows the jobs of the last picture: a picture that loads drops the jobs of the older ones", () => {
  const session = new Session();
  for (const { message } of recorded("small", 5)) session.receive(message, {});
  // the open has the jobs of picture 1 (the mesh, the reference); the twist of the fifth step
  // has only its mesh
  expect(session.jobs.map((job) => [job.id, job.name, job.state])).toEqual([
    [5001, "mesh", "done"],
  ]);
  const ends = new JobEnds();
  ends.see(session.jobs, 0);
  expect(ends.shown(session.jobs, 10).map((job) => job.id)).toEqual([5001]);
});
