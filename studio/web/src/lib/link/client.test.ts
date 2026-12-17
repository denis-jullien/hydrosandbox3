import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { CONNECT_LIMIT_MS, Link, RETRY_MS, SLOW_CONNECT_MS } from "./client.ts";
import { PROTOCOL, type Arrays, type ServerMessage } from "./protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";

const URL = "ws://127.0.0.1:8765/ws";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** A link on fake sockets, with each message that its handler got. */
function linked() {
  const sockets = fakeSockets();
  const link = new Link(URL, sockets.make);
  const got: { message: ServerMessage; arrays: Arrays }[] = [];
  link.onmessage((message, arrays) => got.push({ message, arrays }));
  return { link, got, sockets };
}

const opens = (sent: string[]) =>
  sent.filter((text) => JSON.parse(text).type === "open").length;

test("a message with arrays reaches the handler with its typed arrays", () => {
  const { link, got, sockets } = linked();
  expect(link.state).toBe("connecting");
  const socket = sockets.made[0];
  expect(socket.url).toBe(URL);
  expect(socket.binaryType).toBe("arraybuffer");
  socket.open();
  expect(link.state).toBe("open");
  expect(socket.sent.map((text) => JSON.parse(text))).toEqual([
    { type: "open", protocol: PROTOCOL },
  ]);
  const record = recorded("small", 1);
  const first = record.findIndex(({ message }) => message.type === "part");
  socket.play(record.slice(0, first + 1));
  // the part comes only after its last frame
  expect(got.map(({ message }) => message.type)).toEqual([
    "session",
    "picture",
    "craft",
    "tree",
    "params",
    "scene",
    "part",
  ]);
  const { message, arrays } = got[first];
  const entries =
    record[first].message.type === "part" ? record[first].message.arrays : [];
  expect(message).toEqual(record[first].message);
  expect(Object.keys(arrays)).toEqual(entries.map((entry) => entry.name));
  const [n] = entries.find((entry) => entry.name === "loft_points")!.shape;
  const [k] = entries.find((entry) => entry.name === "loft_triangles")!.shape;
  expect(arrays.loft_points).toBeInstanceOf(Float32Array);
  expect(arrays.loft_points.length).toBe(n * 3);
  expect(arrays.loft_triangles).toBeInstanceOf(Uint32Array);
  expect(arrays.loft_triangles.length).toBe(k * 3);
  expect(Object.keys(arrays)).toEqual([
    "loft_points",
    "loft_triangles",
    "loft_station",
    "outline_points",
    "outline_starts",
  ]);
  // the values are those of the frame
  expect(arrays.loft_points[0]).toBe(
    new Float32Array(record[first].frames[0])[0],
  );
  expect(got[0].arrays).toEqual({}); // no arrays: an empty record
});

test("an f8 frame gives a Float64Array, and an f8 frame of 4 bytes a number is refused", () => {
  const { got, sockets } = linked();
  const socket = sockets.made[0];
  socket.open();
  const samples = {
    type: "live_samples",
    t_s: 1,
    epoch: 0,
    channels: [],
    dropped: 0,
    arrays: [
      { name: "time_s", dtype: "f8", shape: [2] },
      { name: "value", dtype: "f4", shape: [2] },
    ],
  };
  socket.frame(JSON.stringify(samples));
  socket.frame(new Float64Array([12.06, 12.065]).buffer);
  socket.frame(new Float32Array([-0.152, -0.151]).buffer);
  expect(got).toHaveLength(1);
  expect(got[0].message).toEqual(samples);
  expect(got[0].arrays.time_s).toBeInstanceOf(Float64Array);
  expect(Array.from(got[0].arrays.time_s)).toEqual([12.06, 12.065]);
  expect(got[0].arrays.value).toBeInstanceOf(Float32Array);
  const error = vi.spyOn(console, "error").mockImplementation(() => {});
  socket.frame(JSON.stringify(samples));
  socket.frame(new ArrayBuffer(4 * 2)); // the size of f4, not of f8
  expect(error.mock.calls[0][1]).toEqual(
    new Error("the frame of time_s has 8 bytes, not 16"),
  );
  expect(got).toHaveLength(1);
  expect(socket.closed).toBe(true);
  error.mockRestore();
});

test("a frame of the wrong size closes the socket and the link tries again", () => {
  const { got, sockets } = linked();
  const socket = sockets.made[0];
  socket.open();
  socket.frame(
    JSON.stringify({
      type: "reference",
      arrays: [{ name: "points", dtype: "f4", shape: [2, 3] }],
    }),
  );
  const error = vi.spyOn(console, "error").mockImplementation(() => {});
  socket.frame(new ArrayBuffer(4 * 5)); // 5 numbers, not 6
  expect(error.mock.calls[0][1]).toEqual(
    new Error("the frame of points has 20 bytes, not 24"),
  );
  expect(got).toEqual([]);
  expect(socket.closed).toBe(true);
  // a frame that the socket still gives after the fault does not throw again
  socket.frame(new ArrayBuffer(4 * 6));
  socket.frame(JSON.stringify({ type: "session", t_s: 0 }));
  expect(error).toHaveBeenCalledTimes(1);
  expect(got).toEqual([]);
  error.mockRestore();
  vi.advanceTimersByTime(RETRY_MS[0]);
  expect(sockets.made).toHaveLength(2);
  // the new socket starts with no half-joined message
  sockets.made[1].open();
  sockets.made[1].play(recorded("small", 1).slice(0, 1));
  expect(got.map(({ message }) => message.type)).toEqual(["session"]);
});

test("close() takes the handlers off the socket and drops a half-joined message", () => {
  const { link, got, sockets } = linked();
  const socket = sockets.made[0];
  socket.open();
  socket.frame(
    JSON.stringify({
      type: "reference",
      arrays: [{ name: "points", dtype: "f4", shape: [2, 3] }],
    }),
  );
  link.close();
  expect(socket.closed).toBe(true);
  expect([
    socket.onopen,
    socket.onmessage,
    socket.onerror,
    socket.onclose,
  ]).toEqual([null, null, null, null]);
  socket.frame(new ArrayBuffer(4 * 6)); // nothing listens
  expect(got).toEqual([]);
});

test("after a close the link tries again and sends open", () => {
  const { link, sockets } = linked();
  const states: string[] = [];
  link.onstate((state) => states.push(state));
  sockets.made[0].open();
  sockets.made[0].close(); // the server ends
  expect(link.state).toBe("closed");
  // 1 s, 2 s, 4 s, then each 10 s
  for (const [index, delay] of [1000, 2000, 4000, 10000, 10000].entries()) {
    expect(sockets.made).toHaveLength(index + 1);
    vi.advanceTimersByTime(delay - 1);
    expect(sockets.made).toHaveLength(index + 1);
    vi.advanceTimersByTime(1);
    expect(sockets.made).toHaveLength(index + 2);
    expect(link.state).toBe("connecting");
    sockets.made[index + 1].close(); // no server yet
    expect(link.state).toBe("closed");
  }
  vi.advanceTimersByTime(10000);
  const socket = sockets.made.at(-1)!;
  socket.open();
  expect(link.state).toBe("open");
  expect(opens(socket.sent)).toBe(1); // a new link sends open again
  expect(states.slice(0, 3)).toEqual(["open", "closed", "connecting"]);
});

test("a session that opens starts the delays again; a refusal does not", () => {
  const { link, sockets } = linked();
  sockets.made[0].close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].close();
  vi.advanceTimersByTime(2000);
  // the server refuses the page: the next try is not sooner
  const refused = sockets.made[2];
  refused.open();
  refused.frame(JSON.stringify({ type: "refused", message: "no", t_s: 0 }));
  refused.close();
  vi.advanceTimersByTime(3999);
  expect(sockets.made).toHaveLength(3);
  vi.advanceTimersByTime(1);
  expect(sockets.made).toHaveLength(4);
  // a session opens: after its close the first delay is 1 s again
  const good = sockets.made[3];
  good.open();
  good.play(recorded("small", 1).slice(0, 1));
  good.close();
  vi.advanceTimersByTime(1000);
  expect(sockets.made).toHaveLength(5);
  link.close(); // the page ends the link: no more tries
  expect(sockets.made[4].closed).toBe(true);
  vi.advanceTimersByTime(60000);
  expect(sockets.made).toHaveLength(5);
  expect(link.state).toBe("closed");
});

test("send gives false while the link is not open", () => {
  const { link, sockets } = linked();
  expect(link.send({ type: "stop", job: 1 })).toBe(false);
  sockets.made[0].open();
  expect(link.send({ type: "stop", job: 1 })).toBe(true);
  expect(JSON.parse(sockets.made[0].sent.at(-1)!)).toEqual({
    type: "stop",
    job: 1,
  });
});

test("a connect that hangs is closed at its time limit and the link tries again", () => {
  const { link, sockets } = linked();
  const states: string[] = [];
  link.onstate((state) => states.push(state));
  const hung = sockets.made[0];
  vi.advanceTimersByTime(CONNECT_LIMIT_MS - 1);
  expect(link.state).toBe("connecting");
  expect(hung.closed).toBe(false);
  vi.advanceTimersByTime(1);
  expect(hung.closed).toBe(true);
  expect(hung.onopen).toBe(null); // nothing of the hung socket reaches the link
  expect(link.state).toBe("closed");
  // then as after a close: 1 s, and a new socket
  vi.advanceTimersByTime(RETRY_MS[0]);
  expect(sockets.made).toHaveLength(2);
  expect(states).toEqual(["closed", "connecting"]);
  hung.open(); // a late open of the old socket changes nothing
  expect(link.state).toBe("connecting");
  sockets.made[1].open();
  expect(link.state).toBe("open");
  vi.advanceTimersByTime(CONNECT_LIMIT_MS * 2); // an open socket has no time limit
  expect(link.state).toBe("open");
  expect(sockets.made[1].closed).toBe(false);
  link.close();
});

test("a connect is slow after its slow time, until it opens or closes", () => {
  const { link, sockets } = linked();
  const slow: boolean[] = [];
  link.onslow((value) => slow.push(value));
  vi.advanceTimersByTime(SLOW_CONNECT_MS - 1);
  expect(link.slow).toBe(false);
  vi.advanceTimersByTime(1);
  expect(link.slow).toBe(true);
  sockets.made[0].open();
  expect(link.slow).toBe(false);
  expect(slow).toEqual([true, false]);
  // a fast connect is never slow
  sockets.made[0].close();
  vi.advanceTimersByTime(RETRY_MS[0]);
  sockets.made[1].open();
  vi.advanceTimersByTime(SLOW_CONNECT_MS * 2);
  expect(slow).toEqual([true, false]);
  // a slow connect that the time limit ends is not slow after it
  sockets.made[1].close(); // the second close: the next try is after 2 s
  vi.advanceTimersByTime(RETRY_MS[1] + CONNECT_LIMIT_MS);
  expect(slow).toEqual([true, false, true, false]);
  expect(link.state).toBe("closed");
  link.close();
  expect(link.slow).toBe(false);
});
