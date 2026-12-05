// The times of each picture of the server on the page, for the measure of the viewer
// (scripts/measure_viewer.py). Each mark is a `performance.now()` value: ms from the start of
// the navigation. Each mark is set one time; the held messages of a new link do not change it.
// The page only writes these numbers: nothing in the page depends on them.
import type { PictureMessage, ServerMessage } from "#lib/link/protocol.ts";

/** The marks of one picture. Each is null until it comes. */
export type PictureTime = {
  /** The number of the picture. */
  picture: number;
  /** Why the server made it. */
  cause: PictureMessage["cause"];
  /** The shown paths of the outside files whose change started it (its first message). */
  files: string[];
  /** The page got `picture` with the state `loading`. */
  loading_ms: number | null;
  /** The page got the `scene` of this picture. */
  scene_ms: number | null;
  /** The names of the `part` messages that came while this picture was the newest. A `part`
   *  has no picture number: the worker makes one picture at a time. */
  parts: string[];
  /** The page got `picture` with the state `shape`. */
  shape_ms: number | null;
  /** The first frame that the page drew after it applied that message. */
  frame_ms: number | null;
  /** The time of the first animation frame after that frame: a later end, for the record. */
  next_frame_ms: number | null;
  /** The page got a `solve` of this picture with the mesh `current`. */
  mesh_ms: number | null;
  /** The first frame that the page drew after it applied that `solve`. The lattices of the
   *  picture come before it. */
  mesh_frame_ms: number | null;
  /** The page got `picture` with the state `complete`: each job of the picture ended. */
  complete_ms: number | null;
  /** The page got `picture` with the state `failed`. */
  failed_ms: number | null;
  /** The first time of each state of each job of the picture, by `<name> <state>`. */
  jobs: Record<string, number>;
};

/** The most entries that `PictureTimes.pictures` keeps: a slider gives about 15 pictures in
 *  one second, and a reader of the times reads only the newest pictures. */
export const KEPT_PICTURES = 200;

export class PictureTimes {
  /** One entry for each picture, in the order of their first message: the last
   *  `KEPT_PICTURES` pictures only. */
  readonly pictures: PictureTime[] = [];
  /** The entries that can still get a frame mark: only the newest picture and the one before
   *  it. So a frame looks at two entries at most, however long the session is. */
  private open: PictureTime[] = [];
  /** The entries that got `frame_ms` at the last frame and wait for the next animation
   *  frame. */
  private drawn: PictureTime[] = [];

  /** The page got `message` at `now`. */
  message(message: ServerMessage, now: number): void {
    if (message.type === "picture") {
      const entry = this.entryOf(message);
      if (message.state === "loading") entry.loading_ms ??= now;
      if (message.state === "shape") entry.shape_ms ??= now;
      if (message.state === "complete") entry.complete_ms ??= now;
      if (message.state === "failed") entry.failed_ms ??= now;
    }
    if (message.type === "scene") {
      const entry = this.find(message.picture);
      if (entry) entry.scene_ms ??= now;
    }
    if (message.type === "part") {
      const newest = this.pictures[this.pictures.length - 1];
      if (newest) newest.parts.push(message.name);
    }
    if (message.type === "job") {
      const entry = this.find(message.picture);
      if (entry) entry.jobs[`${message.name} ${message.state}`] ??= now;
    }
    if (message.type === "solve" && message.mesh.state === "current") {
      const entry = this.find(message.picture);
      if (entry) entry.mesh_ms ??= now;
    }
  }

  /** A frame was drawn at `now`. True when an entry got its `frame_ms` now: the page then asks
   *  for the next animation frame (`nextFrame`). */
  frame(now: number): boolean {
    let marked = false;
    for (const entry of this.open) {
      if (
        entry.shape_ms !== null &&
        entry.shape_ms < now &&
        entry.frame_ms === null
      ) {
        entry.frame_ms = now;
        this.drawn.push(entry);
        marked = true;
      }
      if (entry.mesh_ms !== null && entry.mesh_ms < now)
        entry.mesh_frame_ms ??= now;
    }
    return marked;
  }

  /** The animation frame after a frame that set `frame_ms` came at `now`. */
  nextFrame(now: number): void {
    for (const entry of this.drawn) entry.next_frame_ms ??= now;
    this.drawn = [];
  }

  private find(number: number): PictureTime | undefined {
    // the newest entries first: a message is nearly always of the newest picture
    for (let k = this.pictures.length - 1; k >= 0; k -= 1)
      if (this.pictures[k].picture === number) return this.pictures[k];
    return undefined;
  }

  /** The entry of the picture of `message`; a new one when it has none. */
  private entryOf(message: PictureMessage): PictureTime {
    const found = this.find(message.picture);
    if (found) return found;
    const made: PictureTime = {
      picture: message.picture,
      cause: message.cause,
      files: [...message.files],
      loading_ms: null,
      scene_ms: null,
      parts: [],
      shape_ms: null,
      frame_ms: null,
      next_frame_ms: null,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
      failed_ms: null,
      jobs: {},
    };
    this.pictures.push(made);
    if (this.pictures.length > KEPT_PICTURES)
      this.pictures.splice(0, this.pictures.length - KEPT_PICTURES);
    this.open = [...this.open.slice(-1), made];
    return made;
  }
}
