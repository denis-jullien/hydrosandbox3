// The rule of the job status card: which jobs it shows. The session keeps the jobs of the last
// picture (a picture that loads drops the ended jobs of the older ones). A job that waits or
// runs is shown. A job that is done or stopped leaves the card `LEAVE_MS` after the page saw it
// end: the person saw its end, and the list must not grow with old jobs. A failed job stays
// until the person clears it (its message is the cause). A job is known by its id and its name: a new job with
// the key of an old one (a new server) that waits or runs starts again with no end time.
import { ENDED, type JobMessage } from "#lib/link/protocol.ts";

/** The time that a job that is done or stopped stays in the card, ms. */
export const LEAVE_MS = 5000;

/** The key of a job. */
export function jobKey(job: JobMessage): string {
  return `${job.id}:${job.name}`;
}

/** What the card knows of the ends: when it saw each job end (done or stopped), and the
 *  failed jobs that the person cleared. */
export class JobEnds {
  readonly endedAt = new Map<string, number>();
  readonly cleared = new Set<string>();

  /** Take the jobs at the time `now` (ms). True when something changed. */
  see(jobs: readonly JobMessage[], now: number): boolean {
    let changed = false;
    for (const job of jobs) {
      const key = jobKey(job);
      if (!ENDED.includes(job.state)) {
        changed = this.endedAt.delete(key) || changed;
        changed = this.cleared.delete(key) || changed;
      } else if (job.state !== "failed" && !this.endedAt.has(key)) {
        this.endedAt.set(key, now);
        changed = true;
      }
    }
    return changed;
  }

  /** The jobs that the card shows at the time `now` (ms). */
  shown(jobs: readonly JobMessage[], now: number): JobMessage[] {
    return jobs.filter((job) => {
      const key = jobKey(job);
      if (job.state === "failed") return !this.cleared.has(key);
      const at = this.endedAt.get(key);
      return at === undefined || now - at < LEAVE_MS;
    });
  }

  /** The next time (ms) at which a shown job leaves, or null. */
  nextLeave(jobs: readonly JobMessage[], now: number): number | null {
    let next: number | null = null;
    for (const job of jobs) {
      const at = this.endedAt.get(jobKey(job));
      if (at === undefined || now - at >= LEAVE_MS) continue;
      next = Math.min(next ?? Infinity, at + LEAVE_MS);
    }
    return next;
  }

  /** The person clears the failed job `job`. */
  clear(job: JobMessage): void {
    this.cleared.add(jobKey(job));
  }
}
