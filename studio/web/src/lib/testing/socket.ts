// A fake websocket for the unit tests of the link: a test opens it, gives it frames and
// closes it; it keeps what the page sends.
import type { SocketLike } from "#lib/link/client.ts";
import type { Recorded } from "#lib/testing/record.ts";

export class FakeSocket implements SocketLike {
  binaryType = "blob";
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string | ArrayBuffer }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  /** The JSON texts that the page sent. */
  readonly sent: string[] = [];
  closed = false;

  constructor(readonly url: string) {}

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.onclose?.();
  }

  /** The server accepts the connection. */
  open(): void {
    this.onopen?.();
  }

  /** The server sends a text frame or a binary frame. */
  frame(data: string | ArrayBuffer): void {
    this.onmessage?.({ data });
  }

  /** The server sends recorded messages with their frames. */
  play(messages: Recorded[]): void {
    for (const { message, frames } of messages) {
      this.frame(JSON.stringify(message));
      for (const frame of frames) this.frame(frame);
    }
  }
}

/** A `makeSocket` for `Link` that keeps each socket that it made. */
export function fakeSockets() {
  const made: FakeSocket[] = [];
  const make = (url: string) => {
    const socket = new FakeSocket(url);
    made.push(socket);
    return socket;
  };
  return { made, make };
}
