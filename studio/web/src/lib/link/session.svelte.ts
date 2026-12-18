// The state of the page: what the server sent in this session. The view and the panels read it.
import { SvelteMap } from "svelte/reactivity";
import { Command } from "#lib/live/command.svelte.ts";
import { LiveState } from "#lib/live/state.svelte.ts";
import { ParamChanges } from "#lib/state/params.svelte.ts";
import type { Link, LinkState } from "./client.ts";
import {
  ENDED,
  type Arrays,
  type CraftMessage,
  type ErrorMessage,
  type JobMessage,
  type LatticeArrays,
  type ParamsMessage,
  type PartArrays,
  type PictureMessage,
  type ReferenceArrays,
  type ReferenceMessage,
  type ResultsMessage,
  type SceneMessage,
  type SelectMessage,
  type ServerMessage,
  type SessionMessage,
  type SolveMessage,
  type SourceMessage,
  type TreeNode,
} from "./protocol.ts";

/** The arrays of a part, with the digest of its message. */
export type PartData = { digest: string; arrays: PartArrays };

/** The arrays of the lattice of a part, with the digest of its message. */
export type LatticeData = { digest: string; arrays: LatticeArrays };

/** A reference: its message, and its arrays (null when it has an error). `current`: the
 *  message came after the last `session` message (a reference of an earlier link stays drawn
 *  until the server sends it again, but its state is not known). */
export type ReferenceData = {
  message: ReferenceMessage;
  arrays: ReferenceArrays | null;
  current: boolean;
};

/** A source file: its message (the curves, or the error of a job `sources` that was stopped
 *  or failed) and its arrays. `current`: the message came after the last `session` message (a
 *  source of an earlier link is not drawn until the server sends it again:
 *  panels/source.ts, `sourceStateOf`). */
export type SourceData = {
  message: SourceMessage;
  arrays: Arrays;
  current: boolean;
};

/** The craft shown, and whether it came on the link now. */
export type Shown = Pick<Session, "craft" | "craftOfThisLink">;

/** True when the craft shown is old beside `error`: the error is of a later picture, or the
 *  craft came on an earlier link (a server that started again counts its pictures from 1). An
 *  error of the picture shown (the worker ended while idle) does not make it old. */
export function isOld(error: ErrorMessage | null, shown: Shown): boolean {
  const { craft } = shown;
  if (error === null || craft === null) return false;
  return !shown.craftOfThisLink || error.picture > craft.picture;
}

export class Session {
  /** The state of the link to the server. */
  link = $state<LinkState>("connecting");
  /** True from a close of the link to the `session` message of the next link: the tries
   *  and the open of a new socket do not hide it. */
  lost = $state(false);
  /** True while a connect of the link takes longer than its slow time (`Link.slow`). */
  slow = $state(false);
  /** True from a `session` message to the next `picture` or `error` message: the picture on
   *  the page is the last one, not yet that of the server now. */
  awaitingPicture = $state(false);
  /** The message of the last refusal of the server, until a session opens. */
  refused = $state<string | null>(null);
  /** The `session` message of the link now. */
  info = $state.raw<SessionMessage | null>(null);
  /** The last picture: its number and its step. */
  picture = $state.raw<PictureMessage | null>(null);
  /** The error of the band, until a later picture has its shape. */
  error = $state.raw<ErrorMessage | null>(null);
  /** The craft of the last good picture. */
  craft = $state.raw<CraftMessage | null>(null);
  /** True when `craft` came on the link now: false from a `session` message to the next
   *  `craft` message. */
  craftOfThisLink = $state(false);
  /** The nodes of the tree of the last good picture. */
  tree = $state.raw<TreeNode[]>([]);
  /** The parameters: of the last load (also of a load whose shape failed). The parameters
   *  card reads it only: it can be one picture newer than the craft, the tree and the scene. */
  params = $state.raw<ParamsMessage | null>(null);
  /** The changes of the parameters card that wait for their picture (state/params.svelte.ts).
   *  The session gives it each `picture` message as it comes. */
  readonly changes = new ParamChanges((name, value, set) =>
    this.setParam(name, value, set),
  );
  /** The scene of the last good picture; null when there is no picture. */
  scene = $state.raw<SceneMessage | null>(null);
  readonly parts = new SvelteMap<string, PartData>();
  readonly lattices = new SvelteMap<string, LatticeData>();
  solve = $state.raw<SolveMessage | null>(null);
  readonly references = new SvelteMap<string, ReferenceData>();
  /** The source files, by their shown path. */
  readonly sources = new SvelteMap<string, SourceData>();
  results = $state.raw<ResultsMessage | null>(null);
  /** The jobs of the session, in the order of their ids. */
  jobs = $state.raw<JobMessage[]>([]);
  /** The line that says the back end of the 3-D view, or why there is no view. */
  backend = $state("Back end: starting");
  /** The last `select` message of an editor (the things of the line of its cursor), or null.
   *  Each message is a new object: the same things again select again. */
  select = $state.raw<SelectMessage | null>(null);
  /** The live desk: what the server sent of a running plant (live/state.svelte.ts). */
  readonly live = new LiveState();
  /** The command of the live desk to the plant (live/command.svelte.ts): one at a time; its
   *  reply comes back in a `live_reply`. */
  readonly command = new Command(
    (message) => this.sender?.send(message) ?? false,
  );

  private sender: Link | null = null;

  /** Take the messages and the states of `link`. */
  connect(link: Link): void {
    this.sender = link;
    this.link = link.state;
    link.onstate((state) => {
      this.link = state;
      if (state === "closed") {
        this.lost = true;
        // the server sends no reply to a page that closed
        this.command.lost();
      }
    });
    link.onslow((slow) => (this.slow = slow));
    link.onmessage((message, arrays) => this.receive(message, arrays));
  }

  /** True when the page shows the last good picture with an error of a later picture
   *  (`isOld`). The view then has less colour. */
  get old(): boolean {
    return isOld(this.error, this);
  }

  /** True when the picture on the page is that of the server now: the link has its session
   *  and its picture, the picture does not load, and a picture with its shape has its scene
   *  (a new page gets the held `picture` before the `scene`). After a failed load the last
   *  good picture is the picture of the server now: the band says the error. */
  get current(): boolean {
    const picture = this.picture;
    if (this.lost || this.awaitingPicture || picture === null) return false;
    if (picture.state === "loading") return false;
    return (
      picture.state === "failed" || this.scene?.picture === picture.picture
    );
  }

  /** Ask the server to stop the job `job`. */
  stop(job: number): void {
    this.sender?.send({ type: "stop", job });
  }

  /** Ask the server to write the value `value` of the parameter `name` into the params file
   *  (into the set in use). `set`: the set in use that the card showed at the change (null:
   *  the written values); the server writes nothing when it is no longer in use. The card
   *  sends through `changes`: one change for each picture. */
  setParam(name: string, value: number, set: string | null): void {
    this.sender?.send({ type: "set_param", name, value, set });
  }

  /** Tell the editors to show the line `line` (from 1) of the craft file `file`; `code`: the
   *  digest of the text that the craft was made from (`craft.code`). */
  reveal(file: string, line: number, code: string): void {
    this.sender?.send({ type: "reveal", file, line, code });
  }

  /** Ask the server to put the set `set` in use (null: the values written in the craft
   *  file). The values of the card that wait are dropped: they are of the set of before. */
  useSet(set: string | null): void {
    this.changes.drop();
    this.sender?.send({ type: "use_set", set });
  }

  receive(message: ServerMessage, arrays: Arrays): void {
    switch (message.type) {
      case "session":
        // a new link: the held messages come again (the error, the solve and the results too,
        // when they stay). The picture, the parts and the references stay drawn until they
        // come.
        this.refused = null;
        this.lost = false;
        this.awaitingPicture = true;
        this.info = message;
        this.error = null;
        this.craftOfThisLink = false;
        this.solve = null;
        this.results = null;
        this.jobs = [];
        this.changes.forget();
        // the server sends its held live messages again (also the held batches)
        this.live.clear();
        for (const [name, data] of [...this.references]) {
          if (data.current)
            this.references.set(name, { ...data, current: false });
        }
        for (const [file, data] of [...this.sources]) {
          if (data.current) this.sources.set(file, { ...data, current: false });
        }
        return;
      case "refused":
        this.refused = message.message;
        return;
      case "picture":
        // the last one wins: an end while idle gives the same number with a new state. A
        // late page gets the held picture `complete` with no `shape`: it has its shape too.
        this.awaitingPicture = false;
        this.picture = message;
        this.changes.picture(message);
        if (
          (message.state === "shape" || message.state === "complete") &&
          this.error !== null &&
          message.picture > this.error.picture
        )
          this.error = null;
        // the jobs of the older pictures ended (the worker makes one picture at a time): they
        // go, as the server drops them from its held messages
        if (message.state === "loading")
          this.jobs = this.jobs.filter(
            (job) =>
              job.picture >= message.picture || !ENDED.includes(job.state),
          );
        return;
      case "error":
        // the held order sends the picture before the error; an error with no picture (a
        // worker that is not ready at the open) also ends the wait: the band says the error
        this.awaitingPicture = false;
        this.error = message;
        return;
      case "select":
        this.select = message;
        return;
      case "craft": {
        // the references and the sources of the files that the craft does not name go
        this.craft = message;
        this.craftOfThisLink = true;
        for (const name of [...this.references.keys()]) {
          if (message.things[`references.${name}`] === undefined)
            this.references.delete(name);
        }
        const shown = new Set(message.files.map((file) => file.shown));
        for (const file of [...this.sources.keys()])
          if (!shown.has(file)) this.sources.delete(file);
        return;
      }
      case "tree":
        this.tree = message.nodes;
        return;
      case "params":
        this.params = message;
        return;
      case "scene": {
        // the server does not send again a part with the same digest: the parts stay, and
        // the scene removes those that it does not name
        this.scene = message;
        const names = new Set(message.parts.map((part) => part.name));
        for (const map of [this.parts, this.lattices]) {
          for (const name of [...map.keys()])
            if (!names.has(name)) map.delete(name);
        }
        return;
      }
      case "part":
        // a new loft: the lattice of the old loft goes (the lattice of the new mesh comes in
        // its own message)
        if (this.parts.get(message.name)?.digest !== message.digest)
          this.lattices.delete(message.name);
        this.parts.set(message.name, {
          digest: message.digest,
          arrays: arrays as unknown as PartArrays,
        });
        return;
      case "lattice":
        this.lattices.set(message.name, {
          digest: message.digest,
          arrays: arrays as unknown as LatticeArrays,
        });
        return;
      case "solve":
        this.solve = message;
        return;
      case "reference":
        // the map is in the order in which the messages came (a new session keeps the old
        // entries)
        this.references.delete(message.name);
        this.references.set(message.name, {
          message,
          arrays:
            "error" in message ? null : (arrays as unknown as ReferenceArrays),
          current: true,
        });
        return;
      case "source":
        this.sources.set(message.file, { message, arrays, current: true });
        return;
      case "results":
        this.results = message;
        return;
      case "job": {
        const others = this.jobs.filter((job) => job.id !== message.id);
        this.jobs = [...others, message].sort((a, b) => a.id - b.id);
        return;
      }
      case "live_reply":
        this.live.take(message, arrays);
        this.command.take(message);
        return;
      case "live_link":
      case "live_run":
      case "live_pose":
      case "live_samples":
      case "live_diagnostics":
      case "live_tree":
        this.live.take(message, arrays);
        return;
    }
  }
}
