// The state of the page: what the server sent in this session. The view and the panels read it.
import { SvelteMap } from "svelte/reactivity";
import type { Link, LinkState } from "./client.ts";
import type {
  Arrays,
  CraftMessage,
  JobMessage,
  PartArrays,
  ReferenceArrays,
  ReferenceMessage,
  SceneMessage,
  ServerMessage,
  SessionFile,
} from "./protocol.ts";

/** The arrays of a part, with the hash of its message. */
export type PartData = { hash: string; arrays: PartArrays };

/** A reference: its message, and its arrays (null when it has an error). */
export type ReferenceData = {
  message: ReferenceMessage;
  arrays: ReferenceArrays | null;
};

export class Session {
  /** The state of the link to the server. */
  link = $state<LinkState>("connecting");
  /** True from a close of the link to the next open: the tries of the link do not hide it. */
  lost = $state(false);
  /** The message of the last refusal of the server, until a session opens. */
  refused = $state<string | null>(null);
  /** The top file, from `folder`. */
  top = $state<string | null>(null);
  folder = $state<string | null>(null);
  files = $state.raw<SessionFile[]>([]);
  craft = $state.raw<CraftMessage | null>(null);
  /** The scene of the picture on the page; null until the scene of a new picture comes. */
  scene = $state.raw<SceneMessage | null>(null);
  readonly parts = new SvelteMap<string, PartData>();
  readonly references = new SvelteMap<string, ReferenceData>();
  /** The jobs of the session, in the order of their ids. */
  jobs = $state.raw<JobMessage[]>([]);
  /** The line that says the back end of the 3-D view, or why there is no view. */
  backend = $state("Back end: starting");

  private sender: Link | null = null;

  /** Take the messages and the states of `link`. */
  connect(link: Link): void {
    this.sender = link;
    this.link = link.state;
    link.onstate((state) => {
      this.link = state;
      if (state !== "connecting") this.lost = state === "closed";
    });
    link.onmessage((message, arrays) => this.receive(message, arrays));
  }

  /** Ask the server to stop the job `job`. */
  stop(job: number): void {
    this.sender?.send({ type: "stop", job });
  }

  receive(message: ServerMessage, arrays: Arrays): void {
    switch (message.type) {
      case "session":
        // a new connection: the server sends the references and the jobs again
        this.refused = null;
        this.top = message.top;
        this.folder = message.folder;
        this.files = message.files;
        this.references.clear();
        this.jobs = [];
        return;
      case "refused":
        this.refused = message.message;
        return;
      case "craft":
        this.craft = message;
        if (message.old) return; // the last good picture stays
        // No picture, or a new picture whose scene comes next. The parts stay: the server
        // does not send again a part with the same hash on this connection; a scene removes
        // the parts that it does not have.
        if (
          message.vessel === null ||
          this.scene?.generation !== message.generation
        ) {
          this.scene = null;
        }
        return;
      case "scene": {
        this.scene = message;
        const names = new Set(message.parts.map((part) => part.name));
        for (const name of [...this.parts.keys()]) {
          if (!names.has(name)) this.parts.delete(name);
        }
        return;
      }
      case "part":
        this.parts.set(message.name, {
          hash: message.hash,
          arrays: arrays as unknown as PartArrays,
        });
        return;
      case "reference":
        this.references.set(message.name, {
          message,
          arrays:
            "error" in message ? null : (arrays as unknown as ReferenceArrays),
        });
        return;
      case "job": {
        const others = this.jobs.filter((job) => job.id !== message.id);
        this.jobs = [...others, message].sort((a, b) => a.id - b.id);
        return;
      }
    }
  }
}

/** One line of the band: a sign and words. */
export type BandLine = { sign: string; text: string };

/** The lines of the band: a refusal, no link, an old picture. */
export function bandOf(session: Session): BandLine[] {
  const lines: BandLine[] = [];
  if (session.refused !== null) {
    lines.push({
      sign: "✗",
      text: `the server refused the page: ${session.refused}`,
    });
  }
  if (session.lost) {
    lines.push({ sign: "⚠", text: "no link to the server (trying again)" });
  }
  if (session.craft?.old) {
    const count = session.craft.errors.length;
    lines.push({
      sign: "⚠",
      text: `old: the text has ${count} error${count === 1 ? "" : "s"}`,
    });
  }
  return lines;
}
