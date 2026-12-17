// The link to the server: one websocket. It joins each JSON message with the binary frames of
// its arrays, and it tries again after a close or after a connect that takes too long.
import {
  PROTOCOL,
  type ArrayEntry,
  type Arrays,
  type PageMessage,
  type ServerMessage,
} from "./protocol.ts";

export type LinkState = "connecting" | "open" | "closed";

export type Handler = (message: ServerMessage, arrays: Arrays) => void;

/** The part of a WebSocket that the link uses (a test gives a fake one). */
export type SocketLike = {
  binaryType: string;
  onopen: (() => void) | null;
  onmessage: ((event: { data: string | ArrayBuffer }) => void) | null;
  onclose: (() => void) | null;
  onerror: (() => void) | null;
  send(data: string): void;
  close(): void;
};

/** The delays before each new try after a close: 1 s, 2 s, 4 s, then each 10 s. */
export const RETRY_MS = [1000, 2000, 4000, 10000] as const;

/** The time limit of a connect. A socket that is not open after it is closed, and the link
 *  tries again as after a close. */
export const CONNECT_LIMIT_MS = 5000;

/** A connect that takes longer than this is slow (`Link.slow`): the page says so. */
export const SLOW_CONNECT_MS = 1000;

/** The frames that a message waits for. */
type Waiting = {
  message: ServerMessage;
  entries: ArrayEntry[];
  arrays: Arrays;
};

// The frames are little-endian (the protocol); the typed arrays use the order of the machine.
const LITTLE_ENDIAN = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;

export class Link {
  state: LinkState = "connecting";
  /** True while a connect takes longer than `SLOW_CONNECT_MS`. */
  slow = false;

  private readonly url: string;
  private readonly makeSocket: (url: string) => SocketLike;
  private socket: SocketLike | null = null;
  private handlers: Handler[] = [];
  private watchers: ((state: LinkState) => void)[] = [];
  private slowWatchers: ((slow: boolean) => void)[] = [];
  private waiting: Waiting | null = null;
  private tries = 0; // the closes since the last session that opened
  private timer: ReturnType<typeof setTimeout> | null = null;
  /** The timers of the connect in progress: slow, and the time limit. */
  private connectTimers: ReturnType<typeof setTimeout>[] = [];
  private ended = false;

  constructor(
    url: string,
    makeSocket: (url: string) => SocketLike = browserSocket,
  ) {
    if (!LITTLE_ENDIAN) throw new Error("this machine is not little-endian");
    this.url = url;
    this.makeSocket = makeSocket;
    this.connect();
  }

  /** Call `handler` with each message of the server and its arrays. */
  onmessage(handler: Handler): void {
    this.handlers.push(handler);
  }

  /** Call `handler` with each new state of the link. */
  onstate(handler: (state: LinkState) => void): void {
    this.watchers.push(handler);
  }

  /** Call `handler` each time `slow` changes. */
  onslow(handler: (slow: boolean) => void): void {
    this.slowWatchers.push(handler);
  }

  /** Send a message to the server. False when the link is not open (the message is lost). */
  send(message: PageMessage): boolean {
    if (this.state !== "open" || this.socket === null) return false;
    this.socket.send(JSON.stringify(message));
    return true;
  }

  /** End the link: no more tries. */
  close(): void {
    this.ended = true;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    this.endConnect();
    const socket = this.socket;
    this.socket = null;
    this.waiting = null;
    if (socket) drop(socket);
    this.change("closed");
  }

  private connect(): void {
    this.timer = null;
    this.waiting = null;
    this.change("connecting");
    const socket = this.makeSocket(this.url);
    this.socket = socket;
    socket.binaryType = "arraybuffer";
    this.connectTimers = [
      setTimeout(() => this.setSlow(true), SLOW_CONNECT_MS),
      setTimeout(() => this.giveUp(socket), CONNECT_LIMIT_MS),
    ];
    socket.onopen = () => {
      this.endConnect();
      this.change("open");
      socket.send(JSON.stringify({ type: "open", protocol: PROTOCOL }));
    };
    socket.onmessage = (event) => {
      try {
        this.receive(event.data);
      } catch (error) {
        // a fault in the stream: drop the half-joined message and each later frame of this
        // socket; the close gives a new socket
        console.error("the link closes after a fault in a message", error);
        this.waiting = null;
        socket.onmessage = null;
        socket.close();
      }
    };
    socket.onerror = () => {}; // a close follows
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.endConnect();
      this.socket = null;
      this.change("closed");
      this.retry();
    };
  }

  /** The connect of `socket` passed its time limit: close it and try again. */
  private giveUp(socket: SocketLike): void {
    if (this.socket !== socket) return;
    this.endConnect();
    this.socket = null;
    drop(socket);
    this.change("closed");
    this.retry();
  }

  /** The connect in progress ended (open, closed or given up): clear its timers. */
  private endConnect(): void {
    for (const timer of this.connectTimers) clearTimeout(timer);
    this.connectTimers = [];
    this.setSlow(false);
  }

  private setSlow(slow: boolean): void {
    if (this.slow === slow) return;
    this.slow = slow;
    for (const watcher of this.slowWatchers) watcher(slow);
  }

  private retry(): void {
    if (this.ended) return;
    const delay = RETRY_MS[Math.min(this.tries, RETRY_MS.length - 1)];
    this.tries += 1;
    this.timer = setTimeout(() => this.connect(), delay);
  }

  private receive(data: string | ArrayBuffer): void {
    if (typeof data === "string") {
      if (this.waiting !== null)
        throw new Error("a message came before the frames of the last");
      const message = JSON.parse(data) as ServerMessage;
      if (message.type !== "refused") this.tries = 0; // a session opened
      const entries = "arrays" in message ? message.arrays : [];
      if (entries.length === 0) this.deliver(message, {});
      else this.waiting = { message, entries, arrays: {} };
      return;
    }
    const waiting = this.waiting;
    if (waiting === null)
      throw new Error("a binary frame came with no message");
    const entry = waiting.entries[Object.keys(waiting.arrays).length];
    waiting.arrays[entry.name] = typed(entry, data);
    if (Object.keys(waiting.arrays).length === waiting.entries.length) {
      this.waiting = null;
      this.deliver(waiting.message, waiting.arrays);
    }
  }

  private deliver(message: ServerMessage, arrays: Arrays): void {
    for (const handler of this.handlers) handler(message, arrays);
  }

  private change(state: LinkState): void {
    if (this.state === state) return;
    this.state = state;
    for (const watcher of this.watchers) watcher(state);
  }
}

/** Take the handlers off `socket` and close it: nothing of it reaches the link after this. */
function drop(socket: SocketLike): void {
  socket.onopen = null;
  socket.onmessage = null;
  socket.onerror = null;
  socket.onclose = null;
  socket.close();
}

/** A WebSocket of the browser. Its handlers take an event; the link reads only `data`. */
function browserSocket(url: string): SocketLike {
  return new WebSocket(url) as unknown as SocketLike;
}

/** The bytes of one number of each dtype. */
const BYTES: Record<ArrayEntry["dtype"], number> = { f4: 4, u4: 4, f8: 8 };

/** The typed array of one frame. Its size must be that of the shape. */
function typed(
  entry: ArrayEntry,
  frame: ArrayBuffer,
): Float32Array | Uint32Array | Float64Array {
  const bytes = BYTES[entry.dtype] as number | undefined;
  if (bytes === undefined) {
    throw new Error(
      `the array ${entry.name} has the dtype ${String(entry.dtype)}`,
    );
  }
  const count = entry.shape.reduce((product, size) => product * size, 1);
  if (frame.byteLength !== count * bytes) {
    throw new Error(
      `the frame of ${entry.name} has ${frame.byteLength} bytes, not ${count * bytes}`,
    );
  }
  if (entry.dtype === "f4") return new Float32Array(frame);
  if (entry.dtype === "u4") return new Uint32Array(frame);
  return new Float64Array(frame);
}
