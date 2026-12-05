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
  /** The page got `picture` with the state `loading`. */
  loading_ms: number | null;
  /** The page got `picture` with the state `shape`. */
  shape_ms: number | null;
  /** The first frame that the page drew after it applied that message. */
  frame_ms: number | null;
  /** The page got a `solve` of this picture with the mesh `current`. */
  mesh_ms: number | null;
  /** The first frame that the page drew after it applied that `solve`. The lattices of the
   *  picture come before it. */
  mesh_frame_ms: number | null;
  /** The page got `picture` with the state `complete`: each job of the picture ended. */
  complete_ms: number | null;
};

export class PictureTimes {
  /** One entry for each picture, in the order of their first message. */
  readonly pictures: PictureTime[] = [];

  /** The page got `message` at `now`. */
  message(message: ServerMessage, now: number): void {
    if (message.type === "picture") {
      const entry = this.entryOf(message.picture, message.cause);
      if (message.state === "loading") entry.loading_ms ??= now;
      if (message.state === "shape") entry.shape_ms ??= now;
      if (message.state === "complete") entry.complete_ms ??= now;
    }
    if (message.type === "solve" && message.mesh.state === "current") {
      const entry = this.pictures.find(
        (each) => each.picture === message.picture,
      );
      if (entry) entry.mesh_ms ??= now;
    }
  }

  /** A frame was drawn at `now`. */
  frame(now: number): void {
    for (const entry of this.pictures) {
      if (entry.shape_ms !== null && entry.shape_ms < now)
        entry.frame_ms ??= now;
      if (entry.mesh_ms !== null && entry.mesh_ms < now)
        entry.mesh_frame_ms ??= now;
    }
  }

  /** The entry of the picture `number`; a new one when it has none. */
  private entryOf(number: number, cause: PictureMessage["cause"]): PictureTime {
    const found = this.pictures.find((each) => each.picture === number);
    if (found) return found;
    const made: PictureTime = {
      picture: number,
      cause,
      loading_ms: null,
      shape_ms: null,
      frame_ms: null,
      mesh_ms: null,
      mesh_frame_ms: null,
      complete_ms: null,
    };
    this.pictures.push(made);
    return made;
  }
}
