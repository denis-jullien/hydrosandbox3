import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { bandOf } from "#lib/panels/shell.ts";
import { Link } from "./client.ts";
import type { ReferenceFailed, ServerMessage } from "./protocol.ts";
import { Session } from "./session.svelte.ts";
import {
  recorded,
  recordedOf,
  recordedStep,
  type Recorded,
} from "#lib/testing/record.ts";
import { madeReference, madeSolve } from "#lib/testing/made.ts";
import { fakeSockets } from "#lib/testing/socket.ts";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** A session on a link of fake sockets, its first socket open. */
function connected() {
  const sockets = fakeSockets();
  const link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  sockets.made[0].open();
  return { session, link, sockets, socket: sockets.made[0] };
}

/** A message with no frames. */
const plain = (message: ServerMessage): Recorded => ({ message, frames: [] });

test("the open of the small record fills the state: the picture, the craft, the tree, the scene and each drawn part", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  expect(session.info?.folder).toBe("/record/small");
  expect(session.info?.params_file).toBe("small.params.json");
  expect(session.picture?.state).toBe("complete");
  expect(session.craft?.name).toBe("small");
  // the editor has the text of the craft file: the session has no field code
  expect("code" in session).toBe(false);
  expect(session.params?.parameters.map((p) => p.name)).toEqual([
    "mass_kg",
    "twist_deg",
  ]);
  expect(session.tree.map((n) => n.label)).toEqual([
    "SOURCES",
    "CRAFT",
    "SOLVE",
    "RESULTS",
  ]);
  const drawn = session.scene!.parts;
  expect([...session.parts.keys()].sort()).toEqual(
    drawn.map((p) => p.name).sort(),
  );
  expect(session.parts.get("wing")?.arrays.loft_points).toBeInstanceOf(
    Float32Array,
  );
  expect(session.parts.get("wing")?.digest).toBe(
    drawn.find((p) => p.name === "wing")!.digest,
  );
  expect(session.error).toBe(null);
  expect(session.old).toBe(false);
  expect(session.current).toBe(true);
  expect(bandOf(session)).toEqual([]);
});

test("a load that fails keeps the last good picture whole; the first text again clears the error", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 2));
  expect(session.scene?.mass.body.mass_kg).toBe(13);
  const { scene, craft, tree } = session;
  const parts = new Map(session.parts);
  socket.play(recordedStep("small", 3));
  expect(session.picture?.state).toBe("failed");
  expect(session.error?.line).toBe(16); // the line of the joint rake
  expect(session.error?.kind).toBe("InvalidDefinition");
  expect(session.old).toBe(true);
  expect(session.scene).toBe(scene);
  expect(session.craft).toBe(craft);
  expect(session.tree).toBe(tree);
  expect(session.parts.size).toBe(parts.size);
  for (const [name, data] of parts) expect(session.parts.get(name)).toBe(data);
  // the params of the failed load are the newer document
  expect(session.params?.picture).toBe(3);
  expect(session.current).toBe(true);
  socket.play(recordedStep("small", 4));
  expect(session.error).toBe(null);
  expect(session.old).toBe(false);
  expect(session.craft?.picture).toBe(4);
  expect(session.scene?.mass.body.mass_kg).toBe(12);
  // the parts did not change: the server does not send them again
  for (const [name, data] of parts) expect(session.parts.get(name)).toBe(data);
});

test("a page that opens after the failure gets the held messages: the failed picture, the error, then the last good picture", () => {
  const { session, socket } = connected();
  const open = recorded("small", 1);
  const step3 = recordedStep("small", 3);
  const failed = step3.find(
    (r) => r.message.type === "picture" && r.message.state === "failed",
  )!;
  const error = step3.find((r) => r.message.type === "error")!;
  // the held order: session, picture, error, craft, tree, params, scene, each part
  socket.play([open[0], failed, error, ...open.slice(2)]);
  expect(session.picture?.state).toBe("failed");
  expect(session.error?.line).toBe(16);
  expect(session.craft?.picture).toBe(1);
  expect(session.old).toBe(true);
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "old: small.py has 1 error" },
  ]);
});

test("an error keeps its band until a shape of a later picture; an end while idle gives the same number with the state failed and the picture is not old", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  const shape = recordedOf("small", "picture", 1);
  // the worker ended while idle: picture 1 again, failed, with an error of picture 1
  socket.play([
    plain({
      type: "error",
      picture: 1,
      kind: "WorkerEnded",
      message: "the worker process ended",
      file: null,
      line: null,
      code: null,
      t_s: 0,
    }),
    plain({ ...shape, state: "failed" }),
  ]);
  expect(session.picture?.state).toBe("failed");
  // the error is of the picture shown: that picture is not old; the band says the error
  expect(session.old).toBe(false);
  expect(bandOf(session)).toEqual([
    {
      sign: "⚠",
      text: "the worker process ended: change the craft file to load it again",
    },
  ]);
  // a later picture that loads does not clear it; only its shape does
  socket.play([plain({ ...shape, picture: 2, state: "loading" })]);
  expect(session.error?.kind).toBe("WorkerEnded");
  expect(session.current).toBe(false);
  socket.play([plain({ ...shape, picture: 2, state: "shape" })]);
  expect(session.error).toBe(null);
});

test("a worker that is not ready at the open: the band goes at the held picture 1 (complete: it has its shape), and the picture has full colour", () => {
  const { session, socket } = connected();
  const open = recorded("small", 1);
  socket.play([
    open[0],
    plain({
      type: "error",
      picture: 0,
      kind: "WorkerNotReady",
      message: "the worker process is not ready after 20 s",
      file: null,
      line: null,
      code: null,
      t_s: 0,
    }),
  ]);
  expect(bandOf(session)).toEqual([
    { sign: "✗", text: "the worker process is not ready" },
  ]);
  socket.play(open.slice(1));
  expect(session.error).toBe(null);
  expect(session.old).toBe(false);
  expect(bandOf(session)).toEqual([]);
});

test("a craft of an earlier link is old: a server that starts again counts its pictures from 1", () => {
  const { session, sockets, socket } = connected();
  const open = recorded("small", 1);
  const craft = recordedOf("small", "craft", 1);
  socket.play([...open, plain({ ...craft, picture: 5 })]);
  expect(session.craft?.picture).toBe(5);
  socket.close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  // the new server: its first load failed; no craft
  const shape = recordedOf("small", "picture", 1);
  sockets.made[1].play([
    open[0],
    plain({ ...shape, picture: 1, state: "failed" }),
    plain({ ...recordedOf("small", "error"), picture: 1 }),
  ]);
  expect(session.craft?.picture).toBe(5); // the earlier picture stays drawn
  expect(session.old).toBe(true);
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "old: small.py has 1 error" },
  ]);
});

test("an error with no craft yet gives a band with no old picture", () => {
  const { session, socket } = connected();
  const open = recorded("small", 1);
  const step3 = recordedStep("small", 3);
  socket.play([
    open[0],
    ...step3.filter((r) => r.message.type !== "picture"),
    step3[step3.length - 1],
  ]);
  expect(session.craft).toBe(null);
  expect(session.error?.line).toBe(16);
  expect(session.old).toBe(false);
  expect(bandOf(session)).toEqual([
    { sign: "✗", text: "small.py has 1 error" },
  ]);
});

test("a scene removes the parts and the lattices that it does not name", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  const scene = recordedOf("small", "scene", 1);
  const corners = { lattice_corners: new Float32Array(12) };
  session.lattices.set("wing", { digest: "x", arrays: corners });
  session.lattices.set("stay", { digest: "y", arrays: corners });
  const parts = scene.parts.filter((part) => part.name !== "stay");
  socket.play([plain({ ...scene, parts })]);
  expect(session.parts.has("stay")).toBe(false);
  expect(session.parts.has("wing")).toBe(true);
  expect([...session.lattices.keys()]).toEqual(["wing", "strut"]);
});

test("a picture shown is current only after its scene: the held order sends the shape first", () => {
  const { session, socket } = connected();
  const open = recorded("small", 1);
  socket.play(open.slice(0, 1)); // the session
  expect(session.current).toBe(false);
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "link open, waiting for the craft" },
  ]);
  socket.play(open.slice(1, 2)); // the picture with the state complete
  expect(session.picture?.state).toBe("complete");
  expect(session.current).toBe(false); // its scene has not come
  expect(bandOf(session)).toEqual([]);
  socket.play(open.slice(2));
  expect(session.current).toBe(true);
});

test("while the link is closed the session says so; the next session brings the held messages", () => {
  const { session, link, sockets, socket } = connected();
  socket.play(recorded("small", 1));
  const parts = session.parts.size;
  socket.close();
  expect(session.link).toBe("closed");
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  expect(session.parts.size).toBe(parts); // the last picture stays
  vi.advanceTimersByTime(1000);
  expect(session.link).toBe("connecting");
  expect(bandOf(session)).toHaveLength(1); // a try does not hide the line
  expect(session.current).toBe(false);
  sockets.made[1].open();
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "link open, waiting for the session" },
  ]);
  const open = recorded("small", 1);
  sockets.made[1].play(open.slice(0, 1));
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "link open, waiting for the craft" },
  ]);
  expect(session.current).toBe(false);
  sockets.made[1].play(open.slice(1));
  expect(bandOf(session)).toEqual([]);
  expect(session.current).toBe(true);
  link.close();
});

test("a first connect that is slow says so; at its time limit the band says no link", () => {
  const sockets = fakeSockets();
  const link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  expect(bandOf(session)).toEqual([]); // a connect of less than 1 s shows nothing
  vi.advanceTimersByTime(1000);
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "connecting to the server" },
  ]);
  vi.advanceTimersByTime(4000); // the time limit of the connect: 5 s
  expect(sockets.made[0].closed).toBe(true);
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  // a later try that is slow keeps only the line of no link
  vi.advanceTimersByTime(1000 + 1000);
  expect(sockets.made).toHaveLength(2);
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  sockets.made[1].open();
  sockets.made[1].play(recorded("small", 1));
  expect(bandOf(session)).toEqual([]);
  link.close();
});

test("a refusal of the server is in the band until a session opens", () => {
  const { session, sockets, socket } = connected();
  socket.frame(
    JSON.stringify({
      type: "refused",
      message: "the page uses protocol 5 and the server uses protocol 6",
      t_s: 0,
    }),
  );
  socket.close();
  expect(bandOf(session)).toEqual([
    {
      sign: "✗",
      text: "the server refused the page: the page uses protocol 5 and the server uses protocol 6",
    },
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(recorded("small", 1));
  expect(bandOf(session)).toEqual([]);
});

test("a new session forgets the jobs and the error; the references stay until a craft says which stay", () => {
  const { session, sockets, socket } = connected();
  const open = recorded("small", 1);
  socket.play(open);
  const job: ServerMessage = {
    type: "job",
    id: 1001,
    picture: 1,
    name: "mesh",
    state: "running",
    fraction: null,
    message: null,
    thing: null,
    things: [],
    t_s: 0,
  };
  const failed: ReferenceFailed = {
    type: "reference",
    name: "hull",
    file: "hull.stl",
    error: { kind: "Stopped", message: "the job was stopped" },
    t_s: 0,
  };
  socket.play([plain(job), plain(failed), ...recordedStep("small", 3)]);
  expect(session.jobs.map((j) => j.id)).toEqual([1001]);
  expect(session.references.get("hull")?.current).toBe(true);
  expect(session.error).not.toBe(null);
  socket.close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(open.slice(0, 1));
  expect(session.jobs).toEqual([]);
  expect(session.error).toBe(null); // the held messages bring it again when it stays
  // the reference stays drawn, but it is not of this session
  expect(session.references.get("hull")?.current).toBe(false);
  sockets.made[1].play(open.slice(1)); // a craft that has the reference: it stays
  expect(session.references.has("hull")).toBe(true);
  const craft = recordedOf("small", "craft", 1);
  const things = Object.fromEntries(
    Object.entries(craft.things).filter(
      ([key]) => !key.startsWith("references."),
    ),
  );
  sockets.made[1].play([plain({ ...craft, things })]); // a craft with no reference
  expect(session.references.size).toBe(0);
});

test("the other messages are kept in their field", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  const solve: ServerMessage = {
    type: "solve",
    picture: 1,
    display: false,
    mesh: { state: "waiting", changed: [], message: null },
    checks: [],
    warnings: [],
    tables: { state: "none", missing: [] },
    t_s: 0,
  };
  const results: ServerMessage = {
    type: "results",
    picture: 1,
    state: "no store",
    message: null,
    store: null,
    code: null,
    no_device: null,
    lines: [],
    t_s: 0,
  };
  socket.play([plain(solve), plain(results)]);
  socket.play([
    {
      message: {
        type: "lattice",
        name: "wing",
        digest: "d",
        arrays: [{ name: "lattice_corners", dtype: "f4", shape: [1, 4, 3] }],
        t_s: 0,
      },
      frames: [new Float32Array(12).buffer],
    },
  ]);
  expect(session.solve).toEqual(solve);
  expect(session.results).toEqual(results);
  expect(session.lattices.get("wing")?.arrays.lattice_corners).toHaveLength(12);
});

/** A reference whose read failed: it was stopped. */
const stopped = (name: string): ReferenceFailed => ({
  type: "reference",
  name,
  file: `${name}.stl`,
  error: { kind: "Stopped", message: "the job was stopped" },
  t_s: 0,
});

test("a reference error replaces the read", () => {
  const { session, socket } = connected();
  socket.play([...recorded("small", 1), madeReference("hull")]);
  expect(session.references.get("hull")?.arrays?.points).toBeInstanceOf(
    Float32Array,
  );
  socket.play([plain(stopped("hull"))]);
  const hull = session.references.get("hull");
  expect(hull?.arrays).toBe(null);
  expect(hull && "error" in hull.message && hull.message.error).toEqual({
    kind: "Stopped",
    message: "the job was stopped",
  });
});

test("the references are in the order in which their messages came, also in a new session", () => {
  const { session, sockets, socket } = connected();
  const open = recorded("small", 1);
  const noReference = open.filter((r) => r.message.type !== "reference");
  socket.play([...noReference, madeReference("x"), plain(stopped("y"))]);
  expect([...session.references.keys()]).toEqual(["x", "y"]);
  // a new link: y comes first, then x; the map has the order of the new messages
  socket.close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play([open[0], plain(stopped("y")), madeReference("x")]);
  expect([...session.references.keys()]).toEqual(["y", "x"]);
  expect([...session.references.values()].map((data) => data.current)).toEqual([
    true,
    true,
  ]);
});

/** A `source` message of the file `file` with no arrays. */
const source = (file: string): ServerMessage => ({
  type: "source",
  file,
  digest: `made-${file}`,
  kind: "reference",
  origin_m: [0, 0, 0],
  axes: [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1],
  ],
  unit: "m",
  parts: [],
  references: ["hull"],
  elements: [],
  sections: [],
  note: null,
  arrays: [],
  t_s: 0,
});

test("a craft drops the sources of the files that it does not name", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  socket.play([plain(source("hull.stl")), plain(source("old.stl"))]);
  expect([...session.sources.keys()]).toEqual(["hull.stl", "old.stl"]);
  socket.play([plain(recordedOf("small", "craft", 2))]); // it names hull.stl only
  expect([...session.sources.keys()]).toEqual(["hull.stl"]);
});

test("a new link marks each held source as not current until it comes again; a source with an error is held as a made one", () => {
  const { session, sockets, socket } = connected();
  const open = recorded("small", 1);
  socket.play(open);
  expect(session.sources.get("hull.stl")?.current).toBe(true);
  socket.close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(open.slice(0, 1)); // the session message of the new link
  expect(session.sources.get("hull.stl")?.current).toBe(false);
  sockets.made[1].play([
    plain({
      type: "source",
      file: "hull.stl",
      digest: "d",
      error: { kind: "Stopped", message: "stopped" },
      t_s: 0,
    }),
  ]);
  const held = session.sources.get("hull.stl")!;
  expect(held.current).toBe(true);
  expect(held.message).toEqual({
    type: "source",
    file: "hull.stl",
    digest: "d",
    error: { kind: "Stopped", message: "stopped" },
    t_s: 0,
  });
});

test("a new session forgets the solve and the results of the link before", () => {
  const { session, sockets, socket } = connected();
  const open = recorded("small", 1);
  socket.play([...open, plain(madeSolve([], 1))]);
  socket.play([
    plain({
      type: "results",
      picture: 1,
      state: "no store",
      message: null,
      store: null,
      code: null,
      no_device: null,
      lines: [],
      t_s: 0,
    }),
  ]);
  expect(session.solve).not.toBe(null);
  expect(session.results).not.toBe(null);
  socket.close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(open.slice(0, 1));
  expect(session.solve).toBe(null);
  expect(session.results).toBe(null);
});

test("stop sends the stop message of the job", () => {
  const { session, socket } = connected();
  session.stop(1003);
  expect(JSON.parse(socket.sent.at(-1)!)).toEqual({
    type: "stop",
    job: 1003,
  });
});

test("the second part of the record lands in its fields: the solve, each lattice, each reference, each source and each job", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  expect(session.solve?.picture).toBe(1);
  expect(session.solve?.mesh.state).toBe("current");
  expect(session.solve?.warnings.map((w) => w.thing)).toEqual(["stay"]);
  expect([...session.lattices.keys()]).toEqual(["wing", "strut", "stay"]);
  expect(session.lattices.get("wing")?.arrays.lattice_corners).toBeInstanceOf(
    Float32Array,
  );
  const hull = session.references.get("hull");
  expect(hull?.arrays?.points).toBeInstanceOf(Float32Array);
  expect([...session.sources.keys()]).toEqual(["hull.stl"]);
  const file = session.sources.get("hull.stl")?.message;
  expect(file !== undefined && "kind" in file && file.kind).toBe("reference");
  expect(session.jobs.map((j) => [j.id, j.name, j.state])).toEqual([
    [1001, "mesh", "done"],
    [1002, "reference hull", "done"],
    [1003, "sources", "done"],
  ]);
});

test("a picture that loads drops the ended jobs of the older pictures", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  const running: ServerMessage = {
    type: "job",
    id: 1003,
    picture: 1,
    name: "reference other",
    state: "running",
    fraction: null,
    message: null,
    thing: null,
    things: [],
    t_s: 0,
  };
  socket.play([plain(running)]);
  const loading = recordedStep("small", 2)[0];
  expect(loading.message).toMatchObject({ type: "picture", state: "loading" });
  socket.play([loading]);
  // a job that did not end stays: only the server says that it ended
  expect(session.jobs.map((j) => j.id)).toEqual([1003]);
});

test("a twist of the wing: its new part drops its old lattice, then the new lattice comes", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 4));
  const old = session.lattices.get("wing");
  const step = recordedStep("small", 5);
  const part = step.findIndex(
    (r) => r.message.type === "part" && r.message.name === "wing",
  );
  socket.play(step.slice(0, part + 1));
  expect(session.lattices.has("wing")).toBe(false);
  expect(session.lattices.get("stay")).toBeDefined(); // its loft did not change
  socket.play(step.slice(part + 1));
  expect(session.lattices.get("wing")?.digest).not.toBe(old?.digest);
  expect(session.picture?.state).toBe("complete");
});

test("a choice of a set drops the value that waits: it does not go into the set that the person chose after it", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  const sent = () =>
    socket.sent
      .map((text) => JSON.parse(text))
      .filter((message) => message.type !== "open");
  session.changes.change("mass_kg", 13, null);
  session.changes.change("mass_kg", 14, null); // it waits
  session.useSet("ballast");
  socket.play(recordedStep("small", 6)); // the picture of the first change, to its shape
  expect(sent()).toEqual([
    { type: "set_param", name: "mass_kg", value: 13, set: null },
    { type: "use_set", set: "ballast" },
  ]);
});

test("the parameters card: a change sends set_param at once, the next waits for the picture of the change; a choice of a set sends use_set; a new link forgets the wait", () => {
  const { session, socket, sockets } = connected();
  socket.play(recorded("small", 1));
  const sent = () =>
    socket.sent
      .map((text) => JSON.parse(text))
      .filter((message) => message.type !== "open");
  session.changes.change("mass_kg", 13, null);
  session.changes.change("mass_kg", 14, null);
  expect(sent()).toEqual([
    { type: "set_param", name: "mass_kg", value: 13, set: null },
  ]);
  // the picture of the change (the step of the record: the server set the mass to 14)
  socket.play(recordedStep("small", 6));
  expect(sent()).toEqual([
    { type: "set_param", name: "mass_kg", value: 13, set: null },
    { type: "set_param", name: "mass_kg", value: 14, set: null },
  ]);
  session.useSet(null);
  session.useSet("ballast");
  expect(sent().slice(2)).toEqual([
    { type: "use_set", set: null },
    { type: "use_set", set: "ballast" },
  ]);
  expect(session.changes.waiting).toBe(true);
  socket.close();
  vi.runOnlyPendingTimers();
  sockets.made[1].open();
  sockets.made[1].play(recorded("small", 1).slice(0, 1)); // the session message
  expect(session.changes.waiting).toBe(false);
});

test("a select message of the editor is session.select: a second one with the same keys is a new object", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  expect(session.select).toBe(null);
  const select = { type: "select", things: ["stay"], t_s: 0 } as const;
  socket.play([plain({ ...select, things: [...select.things] })]);
  const first = session.select;
  expect(first).toEqual(select);
  socket.play([plain({ ...select, things: [...select.things] })]);
  expect(session.select).toEqual(select);
  expect(session.select).not.toBe(first);
});

test("reveal sends the file, the line and the code of a pick", () => {
  const { session, socket } = connected();
  socket.play(recorded("small", 1));
  session.reveal("small.py", 18, "ab");
  expect(
    socket.sent
      .map((text) => JSON.parse(text))
      .filter((message) => message.type !== "open"),
  ).toEqual([{ type: "reveal", file: "small.py", line: 18, code: "ab" }]);
});

test("a command of the live desk goes on the link, its reply comes to the command machine, and a lost link fails it", () => {
  const { session, socket } = connected();
  socket.play(recorded("minipoc"));
  expect(session.command.state).toBe("idle");
  expect(session.command.send("step", 4)).toBe(true);
  expect(JSON.parse(socket.sent.at(-1)!)).toEqual({
    type: "live_command",
    id: 1,
    action: "step",
    steps: 4,
  });
  socket.frame(
    JSON.stringify({
      type: "live_reply",
      id: 1,
      action: "step",
      success: true,
      message: "4 of 4 steps",
      t_s: 0,
    }),
  );
  expect(session.command.state).toBe("done");
  expect(session.command.message).toBe("4 of 4 steps");
  // the live state keeps the reply too
  expect(session.live.reply?.message).toBe("4 of 4 steps");

  vi.advanceTimersByTime(3000);
  session.command.send("reset");
  expect(session.command.state).toBe("pending");
  socket.close();
  // the server sends no reply to a page that closed
  expect(session.command.state).toBe("failed");
});

test("a command while the link is not open does not go", () => {
  const { session, socket } = connected();
  socket.close();
  const sent = socket.sent.length;
  expect(session.command.send("pause")).toBe(false);
  expect(socket.sent).toHaveLength(sent);
  expect(session.command.state).toBe("failed");
});
