// The changes of the values of the parameters that the parameters card sends
// (panels/ParametersCard.svelte). A slider that moves gives many values: the page sends at most
// one change of each name for each picture that came back, and the last value wins. No queue
// of old values: while a change waits for its picture, a later value of the same name takes
// the place of the value that waits. Each change names the set in use that the card showed
// when the person made it: the server writes nothing when that set is no longer in use. A
// choice of a set drops the values that wait. The server writes the params file and gives a
// new picture at once (it does not wait for the poll).
import { SvelteMap } from "svelte/reactivity";
import type { PictureMessage } from "#lib/link/protocol.ts";

/** The states of a picture that end the wait of a change: the picture has its shape, or its
 *  load failed (`complete` comes after `shape`; a page that opens late gets only it). */
const ENDS: readonly PictureMessage["state"][] = [
  "shape",
  "complete",
  "failed",
];

export class ParamChanges {
  /** True while a sent change waits for its picture. */
  waiting = $state(false);
  /** The values that were sent and wait for their picture, by name. */
  private readonly sent = new SvelteMap<string, number>();
  /** The values that wait to be sent, by name, in the order of their first change, each with
   *  the set that the card showed at the change. */
  private readonly next = new SvelteMap<
    string,
    { value: number; set: string | null }
  >();
  /** The number of the last picture that the page got. */
  private last = 0;
  /** The number of the last picture that the page had got when it sent the changes that wait:
   *  a picture with a higher number came after the send. */
  private sentAt = 0;

  /** `send(name, value, set)` sends one change to the server (`Session.setParam`). */
  constructor(
    private readonly send: (
      name: string,
      value: number,
      set: string | null,
    ) => void,
  ) {}

  /** The person chose the value `value` of the parameter `name` while the card showed the set
   *  `set` in use (null: the written values): send it now, or keep it until the picture of
   *  the changes that wait comes back. */
  change(name: string, value: number, set: string | null): void {
    if (!this.waiting) {
      this.sendNow(name, value, set);
      return;
    }
    this.next.set(name, { value, set });
  }

  /** The person chose a set: the values that wait are not sent (they are of the set of
   *  before). The wait for the picture of the sent changes stays. */
  drop(): void {
    this.next.clear();
  }

  /** A `picture` message of the server. A later picture with its shape, or a failed load,
   *  ends the wait: the values that wait go then. */
  picture(message: PictureMessage): void {
    const answered =
      this.waiting &&
      message.picture > this.sentAt &&
      ENDS.includes(message.state);
    this.last = message.picture;
    if (!answered) return;
    this.waiting = false;
    this.sent.clear();
    const next = [...this.next];
    this.next.clear();
    for (const [name, { value, set }] of next) this.sendNow(name, value, set);
  }

  /** A new link: the server can count its pictures from 1, and a change that waits can be
   *  lost. Forget the changes; the card shows the values of the server again. */
  forget(): void {
    this.waiting = false;
    this.sent.clear();
    this.next.clear();
    this.last = 0;
    this.sentAt = 0;
  }

  /** The value of `name` that the person chose and that waits (to be sent, or for its
   *  picture), or null: the card shows the value of the params message. */
  chosen(name: string): number | null {
    return this.next.get(name)?.value ?? this.sent.get(name) ?? null;
  }

  private sendNow(name: string, value: number, set: string | null): void {
    this.sent.set(name, value);
    this.sentAt = this.last;
    this.waiting = true;
    this.send(name, value, set);
  }
}
