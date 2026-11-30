import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Link } from "./client.ts";
import { withReferenceGroups } from "#lib/panels/tree.ts";
import type { CraftMessage, ReferenceFailed } from "./protocol.ts";
import { bandOf, Session } from "./session.svelte.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** A session on a link of fake sockets. */
function connected() {
  const sockets = fakeSockets();
  const link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  return { session, link, sockets };
}

test("the recorded session fills the state of the page", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  sockets.made[0].play(recorded());
  expect(session.top).toBe("cat.yaml");
  expect(session.files.map((file) => file.path)).toContain("aft.yaml");
  expect(session.craft?.vessel?.name).toBe("cat");
  expect(session.scene?.parts).toHaveLength(7);
  expect([...session.parts.keys()]).toEqual(
    session.scene!.parts.map((part) => part.name),
  );
  expect(session.parts.get("front_foil")?.arrays.loft_points).toBeInstanceOf(
    Float32Array,
  );
  const planform = session.references.get("planform");
  expect(planform && "groups" in planform.message).toBe(true);
  expect(planform?.arrays?.points.length).toBe(6 * 3);
  expect(session.jobs.map((job) => [job.id, job.state])).toEqual([
    [1, "done"],
    [2, "done"],
    [3, "done"],
  ]);
  expect(session.craft?.checks.some((row) => row.state === "waiting")).toBe(
    false,
  );
  expect(bandOf(session)).toEqual([]);
});

test("the recorded session of the catamaran with masses gives the mass, the point masses, the radar and the body row of Mass", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  sockets.made[0].play(recorded("cat_mass"));
  expect(session.top).toBe("cat_mass.yaml");
  const scene = session.scene!;
  expect(scene.mass.total.mass_kg).toBeCloseTo(71.1, 9);
  expect(scene.mass.body.mass_kg).toBeCloseTo(70.3, 9);
  expect(scene.mass.total.axes).toHaveLength(3);
  expect(scene.point_masses.map((m) => [m.name, m.frame])).toEqual([
    ["rudder_mass_stbd", "rake_stbd"],
    ["rudder_mass_port", "rake_port"],
  ]);
  expect(scene.radars.map((r) => [r.name, r.frame])).toEqual([
    ["radar", "body"],
  ]);
  const mass = session.craft!.tree[1].children.find((g) => g.id === "mass")!;
  expect(mass.children.map((row) => [row.id, row.thing, row.icon])).toEqual([
    ["mass/body", "top.body", "body"],
    ["mass/rudder_mass_stbd", "rudder_mass_stbd", "point_mass"],
    ["mass/rudder_mass_port", "rudder_mass_port", "point_mass"],
  ]);
  expect(session.craft!.things["top.body"].kind).toBe("body");
});

test("a craft message that is old keeps the parts and sets the band", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  const scene = session.scene;
  const good = record.find(({ message }) => message.type === "craft")!
    .message as CraftMessage;
  const error = {
    kind: "InvalidCraft",
    message: "a value is not a number",
    file: "cat.yaml",
    line: 9,
    column: 3,
    path: ["values", "beam_m"],
  };
  sockets.made[0].frame(
    JSON.stringify({ ...good, generation: 2, old: true, errors: [error] }),
  );
  expect(session.craft?.old).toBe(true);
  expect(session.scene).toBe(scene);
  expect(session.parts.size).toBe(7);
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "old: the text has 1 error" },
  ]);
  sockets.made[0].frame(
    JSON.stringify({
      ...good,
      generation: 3,
      old: true,
      errors: [error, error],
    }),
  );
  expect(bandOf(session)[0].text).toBe("old: the text has 2 errors");
  // a good text again: a new picture, whose scene comes next
  sockets.made[0].frame(JSON.stringify({ ...good, generation: 4 }));
  expect(session.scene).toBe(scene); // until the new scene comes
  expect(session.parts.size).toBe(7); // a part with the same hash is not sent again
  expect(bandOf(session)).toEqual([]);
});

test("a good craft of a new generation keeps the old picture until its scene comes", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  expect(session.current).toBe(true);
  const scene = session.scene!;
  const good = record.find(({ message }) => message.type === "craft")!
    .message as CraftMessage;
  sockets.made[0].frame(JSON.stringify({ ...good, generation: 2 }));
  expect(session.scene).toBe(scene); // the old picture stays on the page
  expect(session.parts.size).toBe(7);
  expect(session.current).toBe(false); // but it is not the picture of this craft
  // the final craft of the same generation (after its jobs) changes nothing
  sockets.made[0].frame(JSON.stringify({ ...good, generation: 2 }));
  expect(session.current).toBe(false);
  sockets.made[0].frame(JSON.stringify({ ...scene, generation: 2 }));
  expect(session.scene?.generation).toBe(2);
  expect(session.current).toBe(true);
});

test("a craft with no vessel and no old picture hides the picture", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  const good = record.find(({ message }) => message.type === "craft")!
    .message as CraftMessage;
  // the same generation too: a craft with no vessel has no picture
  sockets.made[0].frame(JSON.stringify({ ...good, vessel: null }));
  expect(session.scene).toBe(null);
  expect(session.parts.size).toBe(7); // a later scene removes the parts it does not have
});

test("while the link is closed the session says so", () => {
  const { session, link, sockets } = connected();
  expect(session.link).toBe("connecting");
  sockets.made[0].open();
  expect(session.link).toBe("open");
  sockets.made[0].play(recorded());
  sockets.made[0].close();
  expect(session.link).toBe("closed");
  expect(bandOf(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  expect(session.parts.size).toBe(7); // the last picture stays
  vi.advanceTimersByTime(1000);
  expect(session.link).toBe("connecting");
  expect(bandOf(session)).toHaveLength(1); // a try does not hide the line
  expect(session.current).toBe(false);
  // the socket is open, but the session of the new link has not come
  sockets.made[1].open();
  expect(session.link).toBe("open");
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "link open, waiting for the session" },
  ]);
  expect(session.current).toBe(false);
  sockets.made[1].play(recorded().slice(0, 1)); // the session message
  // the server loads: the picture on the page is the last one, not that of the server now
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "link open, waiting for the craft" },
  ]);
  expect(session.current).toBe(false);
  sockets.made[1].play(recorded().slice(1, 2)); // the craft of the same picture
  expect(bandOf(session)).toEqual([]);
  expect(session.current).toBe(true);
  link.close();
});

test("a first connect that is slow says so; at its time limit the band says no link", () => {
  const { session, link, sockets } = connected();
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
  sockets.made[1].play(recorded().slice(0, 2)); // the session and the craft messages
  expect(bandOf(session)).toEqual([]);
  link.close();
});

test("a refusal of the server is in the band until a session opens", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  sockets.made[0].frame(
    JSON.stringify({
      type: "refused",
      message: "the page uses protocol 3 and the server uses protocol 2",
      t_s: 0,
    }),
  );
  sockets.made[0].close();
  expect(bandOf(session)).toEqual([
    {
      sign: "✗",
      text: "the server refused the page: the page uses protocol 3 and the server uses protocol 2",
    },
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(recorded().slice(0, 2));
  expect(bandOf(session)).toEqual([]);
});

test("a new session forgets the jobs; the references stay until the craft says which stay", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  const read = session.references.get("planform")!;
  sockets.made[0].close();
  vi.advanceTimersByTime(1000);
  sockets.made[1].open();
  sockets.made[1].play(record.slice(0, 1));
  expect(session.jobs).toEqual([]);
  expect(session.parts.size).toBe(7); // until the next scene says which parts stay
  // the reference stays drawn (the same message), but it is not of this session
  expect(session.references.get("planform")?.message).toBe(read.message);
  expect(session.references.get("planform")?.current).toBe(false);
  const craft = record[1].message as CraftMessage;
  sockets.made[1].play(record.slice(1, 2)); // a craft that has the reference: it stays
  expect(session.references.has("planform")).toBe(true);
  const things = Object.fromEntries(
    Object.entries(craft.things).filter(
      ([key]) => !key.startsWith("references."),
    ),
  );
  sockets.made[1].frame(JSON.stringify({ ...craft, things })); // a craft with no reference
  expect(session.references.size).toBe(0);
});

test("a craft whose mesh failed does not wait for a scene", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  const good = record[1].message as CraftMessage;
  const tree = good.tree.map((section) => ({
    ...section,
    children: section.children.map((group) =>
      group.id === "mesh" ? { ...group, state: "error" as const } : group,
    ),
  }));
  sockets.made[0].frame(JSON.stringify({ ...good, generation: 2, tree }));
  expect(session.scene).toBe(null);
  expect(session.awaitingScene).toBe(false);
  expect(session.current).toBe(true);
});

test("a craft that does not build has no line in the band: the chip, the tree and the text card say it", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const { session: opened, craft } = recordedCraft("mistake_key");
  sockets.made[0].frame(JSON.stringify(opened));
  sockets.made[0].frame(JSON.stringify(craft));
  expect(session.craft?.vessel).toBe(null);
  expect(craft.errors.length).toBeGreaterThan(0);
  expect(bandOf(session)).toEqual([]);
});

test("a craft that waits for its cut says so in the band", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record.slice(0, 1));
  const good = record[1].message as CraftMessage;
  const checks = [
    {
      name: "step_cut",
      state: "waiting" as const,
      value: null,
      limit: null,
      thing: null,
      message:
        "the parts cut from a STEP solid wait for the job 'build the CAD parts'",
    },
  ];
  sockets.made[0].frame(
    JSON.stringify({ ...good, vessel: null, errors: [], checks }),
  );
  expect(bandOf(session)).toEqual([
    { sign: "◷", text: "the craft waits for the job 'build the CAD parts'" },
  ]);
});

test("a scene keeps only its parts; a reference error replaces the read", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  sockets.made[0].play(record);
  const scene = record.find(({ message }) => message.type === "scene")!.message;
  if (scene.type !== "scene") throw new Error("no scene");
  const parts = scene.parts.filter((part) => part.name !== "front_foil");
  sockets.made[0].frame(JSON.stringify({ ...scene, parts }));
  expect(session.parts.has("front_foil")).toBe(false);
  expect(session.parts.size).toBe(6);
  const error = {
    kind: "Stopped",
    message: "the reading of the reference was stopped",
    file: null,
    line: null,
    column: null,
  };
  sockets.made[0].frame(
    JSON.stringify({
      type: "reference",
      name: "planform",
      file: "planform.stl",
      error,
      t_s: 0,
    }),
  );
  const planform = session.references.get("planform");
  expect(planform?.arrays).toBe(null);
  expect(
    planform && "error" in planform.message && planform.message.error,
  ).toEqual(error);
});

test("the references are in the order in which their messages came, also in a new session", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  const record = recorded();
  const craft = record[1].message as CraftMessage;
  sockets.made[0].frame(JSON.stringify(record[0].message));
  sockets.made[0].frame(JSON.stringify(craft));
  // two references read by jobs: X then Y; the group waits in the message of X
  const failed = (name: string, group: "busy" | null): ReferenceFailed => ({
    type: "reference",
    t_s: 0,
    name,
    file: `${name}.stl`,
    error: {
      kind: "Stopped",
      message: "m",
      file: null,
      line: null,
      column: null,
    },
    marks: { [`references/${name}`]: "unchecked", references: group },
  });
  sockets.made[0].frame(JSON.stringify(failed("x", "busy")));
  sockets.made[0].frame(JSON.stringify(failed("y", null)));
  expect([...session.references.keys()]).toEqual(["x", "y"]);
  // a new generation: y is kept and comes first (the group waits for x), x comes last
  sockets.made[0].frame(JSON.stringify(record[0].message));
  sockets.made[0].frame(JSON.stringify(failed("y", "busy")));
  sockets.made[0].frame(JSON.stringify(failed("x", null)));
  expect([...session.references.keys()]).toEqual(["y", "x"]);
  // the group has the mark of the message that came last
  const tree = withReferenceGroups(craft.tree, session.references);
  const group = tree[0].children.find((n) => n.id === "references")!;
  expect(group.mark).toBe(null);
});

test("stop sends the stop message of the job", () => {
  const { session, sockets } = connected();
  sockets.made[0].open();
  session.stop(3);
  expect(JSON.parse(sockets.made[0].sent.at(-1)!)).toEqual({
    type: "stop",
    job: 3,
  });
});
