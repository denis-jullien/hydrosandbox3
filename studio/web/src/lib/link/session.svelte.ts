// The state of the page: what the server sent in this session. The view and the panels read it.
import { SvelteMap } from "svelte/reactivity";
import { findNode } from "#lib/panels/tree.ts";
import type { Link, LinkState } from "./client.ts";
import {
  GROUP,
  type Arrays,
  type CraftError,
  type CraftMessage,
  type JobMessage,
  type PartArrays,
  type ReferenceArrays,
  type ReferenceMessage,
  type SceneMessage,
  type ServerMessage,
  type SessionFile,
} from "./protocol.ts";

/** The arrays of a part, with the hash of its message. */
export type PartData = { hash: string; arrays: PartArrays };

/** A reference: its message, and its arrays (null when it has an error). `current`: the
 *  message came after the last `session` message (a reference of an earlier link or of older
 *  files stays drawn until the server sends it again, but its state is not known). */
export type ReferenceData = {
  message: ReferenceMessage;
  arrays: ReferenceArrays | null;
  current: boolean;
};

export class Session {
  /** The state of the link to the server. */
  link = $state<LinkState>("connecting");
  /** True from a close of the link to the `session` message of the next link: the tries
   *  and the open of a new socket do not hide it. */
  lost = $state(false);
  /** True while a connect of the link takes longer than its slow time (`Link.slow`). */
  slow = $state(false);
  /** True from a `session` message to the next `craft` message: the picture on the page is
   *  the last one, not yet that of the server now (the server loads). */
  awaitingCraft = $state(false);
  /** True from a good `craft` of a new picture to its `scene`: the old picture stays. A
   *  craft whose group Mesh has an error has no scene: it does not wait. */
  awaitingScene = $state(false);
  /** The message of the last refusal of the server, until a session opens. */
  refused = $state<string | null>(null);
  /** The top file, from `folder`. */
  top = $state<string | null>(null);
  folder = $state<string | null>(null);
  files = $state.raw<SessionFile[]>([]);
  craft = $state.raw<CraftMessage | null>(null);
  /** The scene of the picture on the page. A new picture keeps the old scene until its own
   *  comes (`current` is false for that time); null when there is no picture. */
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
      if (state === "closed") this.lost = true;
    });
    link.onslow((slow) => (this.slow = slow));
    link.onmessage((message, arrays) => this.receive(message, arrays));
  }

  /** True when the picture on the page is that of the server now: the link has its session,
   *  the craft of that session came, and no new picture waits for its scene. */
  get current(): boolean {
    return !this.lost && !this.awaitingCraft && !this.awaitingScene;
  }

  /** Ask the server to stop the job `job`. */
  stop(job: number): void {
    this.sender?.send({ type: "stop", job });
  }

  receive(message: ServerMessage, arrays: Arrays): void {
    switch (message.type) {
      case "session":
        // a new connection, or new files: the craft, the references and the jobs come
        // again. The references stay drawn until the craft says which ones stay.
        this.refused = null;
        this.lost = false;
        this.awaitingCraft = true;
        this.awaitingScene = false;
        this.top = message.top;
        this.folder = message.folder;
        this.files = message.files;
        this.jobs = [];
        for (const [name, data] of [...this.references]) {
          if (data.current)
            this.references.set(name, { ...data, current: false });
        }
        return;
      case "refused":
        this.refused = message.message;
        return;
      case "craft": {
        this.craft = message;
        this.awaitingCraft = false;
        for (const name of [...this.references.keys()]) {
          if (message.things[`references.${name}`] === undefined)
            this.references.delete(name);
        }
        if (message.old) return; // the last good picture stays
        if (message.vessel === null || meshFailed(message)) {
          this.scene = null; // no picture: no scene follows
          this.awaitingScene = false;
        } else if (this.scene?.generation !== message.generation) {
          // a new picture: the old one stays until its scene comes, so that the view does
          // not make each part again. The parts stay too: the server does not send again a
          // part with the same hash on this connection; a scene removes the parts it does
          // not have.
          this.awaitingScene = true;
        }
        return;
      }
      case "scene": {
        this.scene = message;
        this.awaitingScene = false;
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
        // the map is in the order in which the messages came (a new session keeps the old
        // entries): the marks of the last message win (withReferenceGroups)
        this.references.delete(message.name);
        this.references.set(message.name, {
          message,
          arrays:
            "error" in message ? null : (arrays as unknown as ReferenceArrays),
          current: true,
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

/** True when the group Mesh of `craft` has the state `error`: the server sends no scene for
 *  it (the rule of `received` in `hydrosandbox_studio.testing`). The state, not the mark: a
 *  failed gate gives Mesh the mark `fault`, and its scene comes. */
export function meshFailed(craft: CraftMessage): boolean {
  return findNode(craft.tree, GROUP.mesh)?.state === "error";
}

/** True when `craft` has no vessel because it waits for a kept cut: no error, and a check
 *  that waits (its `load` job). */
export function waitsForLoad(craft: CraftMessage): boolean {
  return (
    craft.vessel === null &&
    craft.errors.length === 0 &&
    craft.checks.some((row) => row.state === "waiting")
  );
}

/** One line of a state that a person must see (the header shows it): a sign and words. */
export type BandLine = { sign: string; text: string };

/** The lines of the header: a refusal, a slow first connect, no link, a link that waits for
 *  its craft, an old picture, a craft that does not build or that waits for its cut. */
export function bandOf(session: Session): BandLine[] {
  const lines: BandLine[] = [];
  if (session.refused !== null) {
    lines.push({
      sign: "✗",
      text: `the server refused the page: ${session.refused}`,
    });
  }
  if (!session.lost && session.slow) {
    // the first connect of the page: no link was lost yet
    lines.push({ sign: "◷", text: "connecting to the server" });
  } else if (session.lost && session.link === "open") {
    lines.push({ sign: "◷", text: "link open, waiting for the session" });
  } else if (session.lost) {
    lines.push({ sign: "⚠", text: "no link to the server (trying again)" });
  } else if (session.awaitingCraft) {
    lines.push({ sign: "◷", text: "link open, waiting for the craft" });
  }
  const craft = session.craft;
  if (craft === null || session.awaitingCraft) return lines;
  const count = craft.errors.length;
  const errors = `${count} error${count === 1 ? "" : "s"}`;
  if (craft.old) {
    lines.push({ sign: "⚠", text: `old: the text has ${errors}` });
  } else if (craft.vessel === null && count > 0) {
    lines.push({
      sign: "✗",
      text: `the craft does not build: ${errors}. The first: ${errorWords(craft.errors[0])}`,
    });
  } else if (waitsForLoad(craft)) {
    lines.push({
      sign: "◷",
      text: "the craft waits for the job 'build the CAD parts'",
    });
  }
  return lines;
}

/** The kind and the place of an error: `UnknownKey, cat.yaml:17`. */
function errorWords(error: CraftError): string {
  const kind = error.kind ?? "error";
  if (error.file === null) return kind;
  return error.line === null
    ? `${kind}, ${error.file}`
    : `${kind}, ${error.file}:${error.line}`;
}
