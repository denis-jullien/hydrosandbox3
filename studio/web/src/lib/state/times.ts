// The times of the open of the page, for the measure of the page
// (scripts/measure_workbench_page.py). Each mark is a `performance.now()` value: ms from the
// start of the navigation. Each mark is set one time, at the first open; a later link does not
// change it. The page only reads and writes these numbers: nothing in the page depends on them.
import type { Session } from "#lib/link/session.svelte.ts";
import type { ServerMessage } from "#lib/link/protocol.ts";

/** A message of the server: its type, its name (a part, a reference, a job), the `t_s` of the
 *  server and the time when the page got it. */
export type ServerTime = {
  type: string;
  name: string | null;
  t_s: number;
  at_ms: number;
};

export class OpenTimes {
  /** The first message of the server. */
  firstMessage: number | null = null;
  /** The first `scene` message. */
  scene: number | null = null;
  /** The first `part` message of each part. */
  readonly parts: Record<string, number> = {};
  /** The last `part` message of the parts of the scene, when they are complete. */
  lastPart: number | null = null;
  /** The first `reference` message of each reference. */
  readonly references: Record<string, number> = {};
  /** The first `craft` message with no check that waits. */
  noWaiting: number | null = null;
  /** The view holds all parts of the scene and all references of the craft. */
  complete: number | null = null;
  /** The first frame drawn after `complete`. */
  firstFrame: number | null = null;
  /** The last frame drawn. */
  lastFrame: number | null = null;
  /** Each message of the server, in order. */
  readonly server: ServerTime[] = [];

  /** The page got `message` at `now`. */
  message(message: ServerMessage, now: number): void {
    this.firstMessage ??= now;
    const name =
      "name" in message && typeof message.name === "string"
        ? message.name
        : null;
    this.server.push({
      type: message.type,
      name,
      t_s: message.t_s,
      at_ms: now,
    });
    if (message.type === "scene") this.scene ??= now;
    if (message.type === "part" && !(message.name in this.parts))
      this.parts[message.name] = now;
    if (message.type === "reference" && !(message.name in this.references))
      this.references[message.name] = now;
    if (
      message.type === "craft" &&
      !message.checks.some((check) => check.state === "waiting")
    )
      this.noWaiting ??= now;
  }

  /** The view was made equal to `session` at `now`. */
  applied(session: Session, now: number): void {
    if (this.complete !== null || session.scene === null) return;
    const parts = session.scene.parts.every(
      (part) => session.parts.get(part.name)?.hash === part.hash,
    );
    if (!parts) return;
    this.lastPart ??= Math.max(
      ...session.scene.parts.map((part) => this.parts[part.name] ?? now),
    );
    const references = Object.keys(session.craft?.things ?? {})
      .filter((key) => key.startsWith("references."))
      .map((key) => key.slice("references.".length));
    if (references.every((name) => session.references.has(name)))
      this.complete = now;
  }

  /** A frame was drawn at `now`. */
  frame(now: number): void {
    this.lastFrame = now;
    if (this.complete !== null) this.firstFrame ??= now;
  }
}
