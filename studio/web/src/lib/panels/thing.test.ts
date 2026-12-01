import { expect, test } from "vitest";
import type { CraftMessage, SceneMessage } from "#lib/link/protocol.ts";
import { recordedCraft } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import { craftScene, sceneOfTab } from "#lib/view/tab_scene.ts";
import { pieceCraft } from "./tabs.ts";
import {
  checksOf,
  displayName,
  drivesOf,
  formatNumber,
  frameFacts,
  groupsOf,
  keyRows,
  madeFrom,
  massOf,
  newFacts,
  ownerOf,
  partFacts,
  rowsOfGate,
  shortKey,
  tableOfGroup,
} from "./thing.ts";

const record = recorded();
const craft = record.filter((r) => r.message.type === "craft").at(-1)!
  .message as CraftMessage;
const scene = craftScene(
  record.find((r) => r.message.type === "scene")!.message as SceneMessage,
);
/** The MiniPOC after its measures: a craft message with no scene. */
const minipoc = recordedCraft("minipoc").craft;

test("a number on the screen: 6 significant digits at most, no digit made up, the unit", () => {
  expect(formatNumber(0.38154099999999996, "m")).toBe("0.381541 m");
  expect(formatNumber(-0.766815, "m")).toBe("-0.766815 m");
  expect(formatNumber(0.05, "m")).toBe("0.05 m");
  expect(formatNumber(0, "m")).toBe("0 m");
  expect(formatNumber(-19.999999999999996, "°")).toBe("-20°");
  expect(formatNumber(1234567, "")).toBe("1.23457e+6");
  expect(formatNumber(3)).toBe("3");
});

test("the facts of a frame: parent, kind, pivot and axis in body axes, limits in degrees, signal", () => {
  const rake = scene.frames.find((f) => f.name === "rake_port")!;
  const facts = frameFacts(rake, scene);
  expect(facts.map((f) => [f.name, f.text])).toEqual([
    ["parent", "yaw_port"],
    ["kind", "revolute"],
    ["pivot x, y, z (m, body axes)", "-0.766815, -0.381541, 0.119"],
    ["axis x, y, z (body axes)", "0, 1, 0"],
    ["limits", "-4° to 6°"],
    ["signal", "rake_port.angle"],
  ]);
  // the full values are in the title
  expect(facts[2].full).toBe(
    "-0.766815, -0.38154099999999996, 0.11900000000000001 (m, body axes)",
  );
  const body = frameFacts(scene.frames[0], scene);
  expect(body.map((f) => [f.name, f.text])).toEqual([
    ["parent", "none"],
    ["kind", "no joint"],
    ["pivot x, y, z (m, body axes)", "0, 0, 0"],
  ]);
});

test("the name of a thing on the screen", () => {
  expect(displayName("frames.rake_port")).toBe("rake_port");
  expect(displayName("references.planform")).toBe("planform");
  expect(displayName("rudder_port")).toBe("rudder_port");
  // a key of the top file that is a thing
  expect(displayName("top.body")).toBe("body");
  expect(displayName("top.values")).toBe("values");
});

test("the keys of a thing as rows: the origin is the word of the chip, a formula has its result", () => {
  const rows = keyRows(craft.things.rudder_port.keys);
  expect(rows[0]).toEqual({
    key: "kind",
    text: "strut",
    origin: "typed",
    result: null,
    place: null,
    replaces: null,
  });
  expect(rows.at(-1)).toEqual({
    key: "from.incidence_deg",
    text: "0.0",
    origin: "default",
    result: null,
    place: null,
    replaces: null,
  });
  // the origin `source` of the server is the chip `file`; a typed number has no result
  expect(
    keyRows([
      { key: "y", text: "beam_m / 2", origin: "formula", result: 0.47 },
      { key: "x", text: "1.5", origin: "source", result: 1.5 },
      { key: "z", text: null, origin: "computed", result: null },
    ]),
  ).toEqual([
    {
      key: "y",
      text: "beam_m / 2",
      origin: "formula",
      result: "0.47",
      place: null,
      replaces: null,
    },
    {
      key: "x",
      text: "1.5",
      origin: "file",
      result: null,
      place: null,
      replaces: null,
    },
    {
      key: "z",
      text: "",
      origin: "computed",
      result: null,
      place: null,
      replaces: null,
    },
  ]);
  // a value of a piece: the file and the line of the value in effect, and what it replaces
  expect(
    keyRows([
      {
        key: "tip_z_m",
        text: "0.2",
        origin: "typed",
        result: 0.2,
        file: "cat.yaml",
        line: 12,
        replaces: "0.15",
      },
    ]),
  ).toEqual([
    {
      key: "tip_z_m",
      text: "0.2",
      origin: "typed",
      result: null,
      place: "cat.yaml:12",
      replaces: "0.15",
    },
  ]);
});

test("the groups of the front foil of the catamaran: Keys, then one group for each flap, in the order of the keys", () => {
  const groups = groupsOf(craft.things.front_foil);
  expect(groups.map((g) => [g.id, g.title])).toEqual([
    ["keys", "Keys"],
    ["flaps.front_flap_port", "front_flap_port"],
    ["flaps.front_flap_stbd", "front_flap_stbd"],
  ]);
  // the default `frame` comes after the flaps in the keys; it is in Keys
  expect(groups[0].rows.map((r) => r.key)).toEqual([
    "kind",
    "symmetric",
    "stations",
    "frame",
  ]);
  expect(groups[0].rows.at(-1)).toEqual({
    key: "frame",
    text: "body",
    origin: "default",
    result: null,
    place: null,
    replaces: null,
  });
  expect(groups[1].rows.map((r) => r.key)).toEqual([
    "flaps.front_flap_port.servo",
    "flaps.front_flap_port.hinge_x_over_c",
    "flaps.front_flap_port.eta.0",
    "flaps.front_flap_port.eta.1",
  ]);
  // in its group, a key is written as the file writes it there
  expect(shortKey(groups[1], groups[1].rows[0].key)).toBe("servo");
  expect(shortKey(groups[1], "flaps.front_flap_port.eta.0")).toBe("eta.0");
  expect(shortKey(groups[0], "symmetric")).toBe("symmetric");
});

test("a formula row of the MiniPOC front foil has its result; `from` is a group of its own", () => {
  const groups = groupsOf(minipoc.things.front_foil);
  expect(groups.map((g) => g.id)).toEqual([
    "keys",
    "from",
    "flaps.port_half",
    "flaps.stbd_half",
  ]);
  const eta = groups[2].rows.find((r) => r.key === "flaps.port_half.eta.0")!;
  expect(eta).toEqual({
    key: "flaps.port_half.eta.0",
    text: "1 - flap_eta",
    origin: "formula",
    result: "0.0216165",
    place: null,
    replaces: null,
  });
  expect(groups[1].rows.map((r) => r.key)).toEqual([
    "from.source",
    "from.incidence_deg",
  ]);
});

test("the groups of a frame: Keys (a list index is not a step) and joint", () => {
  const groups = groupsOf(minipoc.things["frames.aft_rake_port"]);
  expect(groups.map((g) => [g.id, g.title])).toEqual([
    ["keys", "Keys"],
    ["joint", "joint"],
  ]);
  expect(groups[0].rows.map((r) => r.key)).toEqual([
    "parent",
    "at_m.0",
    "at_m.1",
    "at_m.2",
  ]);
  expect(groups[1].rows.map((r) => r.key)).toEqual([
    "joint.axis.0",
    "joint.axis.1",
    "joint.axis.2",
    "joint.servo",
    "joint.mirror_command",
  ]);
  expect(shortKey(groups[1], "joint.axis.0")).toBe("axis.0");
});

test("the checks of a part: its gate rows and its source_position row", () => {
  const rows = checksOf(minipoc, "front_foil");
  expect(rows.map((r) => r.name)).toEqual([
    "loft_volume_positive",
    "loft_min_thickness",
    "chordwise_min",
    "ring_aspect",
    "ring_min_width",
    "junction_clearance",
    "normals",
    "step_ratio",
    "source_position",
  ]);
  expect(rows.every((r) => r.thing === "front_foil")).toBe(true);
  expect(checksOf(minipoc, "flap_port")).toEqual([]);
});

test("the rows of a gate: the rows of that gate name only, one for each part", () => {
  const rows = rowsOfGate(minipoc, "ring_aspect");
  expect(rows).toHaveLength(7);
  expect(rows.every((r) => r.name === "ring_aspect")).toBe(true);
  expect(rows.map((r) => r.thing)).toContain("front_foil");
  expect(rowsOfGate(minipoc, "loft_volume_positive")).toHaveLength(9);
  expect(rowsOfGate(minipoc, "no_such_gate")).toEqual([]);
});

test("made from a source: the things of its piece (or of the top file) whose from.source is its name", () => {
  expect(madeFrom(minipoc.things, "/front")).toEqual(["front_foil"]);
  expect(madeFrom(minipoc.things, "front_strut/front")).toEqual([
    "front_strut_port",
    "front_strut_stbd",
  ]);
  expect(madeFrom(minipoc.things, "aft/aft")).toEqual([
    "elevator_port",
    "elevator_stbd",
    "rudder_port",
    "rudder_stbd",
  ]);
  expect(madeFrom(minipoc.things, "/no_such_source")).toEqual([]);
});

test("the table of Parts of the MiniPOC: one row for each foil, strut and pod, with its kind of row and its frame", () => {
  const rows = tableOfGroup(minipoc.tree, minipoc, null, "parts");
  expect(rows.map((r) => [r.name, r.kind])).toEqual([
    ["front_foil", "foil"],
    ["pod_port", "pod"],
    ["pod_stbd", "pod"],
    ["front_strut_stbd", "strut"],
    ["front_strut_port", "strut"],
    ["rudder_stbd", "strut"],
    ["elevator_stbd", "foil"],
    ["rudder_port", "strut"],
    ["elevator_port", "foil"],
  ]);
  // with no scene: the key `frame` of a thing that is not a copy; a copy names the frame of
  // its piece, so it has none here
  const frames = Object.fromEntries(rows.map((r) => [r.name, r.frame]));
  expect(frames.front_foil).toBe("body");
  expect(frames.pod_port).toBe("body");
  expect(frames.rudder_port).toBe(null);
  // each row is the row of the tree: its id selects it, its mark is the mark of the server
  expect(rows[0]).toEqual({
    id: "parts/front_foil",
    name: "front_foil",
    kind: "foil",
    frame: "body",
    mark: "checked",
  });
});

test("the table of a group with the scene: the frame of a part is the frame of the scene", () => {
  const rows = tableOfGroup(craft.tree, craft, scene, "parts");
  const frames = Object.fromEntries(rows.map((r) => [r.name, r.frame]));
  expect(frames.rudder_port).toBe("rake_port");
  expect(frames.front_strut_port).toBe("body");
  // a flap row is a place inside its foil, not a thing of the group
  expect(rows.filter((r) => r.name === "front_foil")).toHaveLength(1);
  expect(rows.map((r) => r.kind)).not.toContain("flap");
});

test("the table of References: one row for each reference, not for its CAD groups", () => {
  const withGroups = minipoc.tree.map((section) => ({
    ...section,
    children: section.children.map((group) =>
      group.id !== "references"
        ? group
        : {
            ...group,
            children: group.children.map((file) => ({
              ...file,
              children: [
                {
                  ...file,
                  id: `${file.id}/wing`,
                  label: "wing",
                  icon: "cadgroup",
                  children: [],
                },
              ],
            })),
          },
    ),
  }));
  const rows = tableOfGroup(withGroups, minipoc, null, "references");
  expect(rows.map((r) => [r.name, r.kind])).toEqual([
    ["lifting_surfaces", "reference"],
    ["hull", "reference"],
  ]);
  expect(tableOfGroup(minipoc.tree, minipoc, null, "no_such_group")).toEqual(
    [],
  );
});

test("the groups of a reference: one group `match`, its rows are `<part>.<index>` (S20)", () => {
  const groups = groupsOf(minipoc.things["references.lifting_surfaces"]);
  const match = groups.filter((g) => g.id === "match");
  expect(match).toHaveLength(1);
  expect(match[0].title).toBe("match");
  expect(match[0].rows.length).toBeGreaterThan(1);
  for (const row of match[0].rows)
    expect(shortKey(match[0], row.key)).toMatch(/^[a-z_]+\.\d+$/);
  expect(shortKey(match[0], "match.front_foil.0")).toBe("front_foil.0");
});

test("a key of three named steps outside `flaps` goes to the group of its first two steps (S20)", () => {
  const made = {
    kind: "part",
    file: "x.yaml",
    key: ["parts", "x"],
    piece: null,
    copy: null,
    note: null,
    written: null,
    in_piece: null,
    keys: [
      { key: "kind", text: "foil", origin: "typed", result: null },
      { key: "a.b.c", text: "1", origin: "typed", result: 1 },
      { key: "a.b.d.0", text: "2", origin: "typed", result: 2 },
    ],
  };
  const groups = groupsOf(made);
  expect(groups.map((g) => [g.id, g.title])).toEqual([
    ["keys", "Keys"],
    ["a.b", "b"],
  ]);
  expect(groups[1].rows.map((r) => shortKey(groups[1], r.key))).toEqual([
    "c",
    "d.0",
  ]);
});

test("Computed leaves out a fact that a key row shows with the same name and text", () => {
  const part = scene.parts.find((p) => p.name === "rudder_port")!;
  const facts = partFacts(part, scene);
  expect(facts.map((f) => [f.name, f.text])).toEqual([
    ["kind", "strut"],
    ["frame", "rake_port"],
  ]);
  // `kind strut` is the key `kind`; `frame rake_port` is not the key `frame rake`
  expect(
    newFacts(facts, craft.things.rudder_port.keys).map((f) => [f.name, f.text]),
  ).toEqual([["frame", "rake_port"]]);
  // a foil on the body: its kind and its frame go, its flaps stay
  const foil = scene.parts.find((p) => p.name === "front_foil")!;
  const left = newFacts(partFacts(foil, scene), craft.things.front_foil.keys);
  expect(left.map((f) => f.name)).not.toContain("kind");
  expect(left.map((f) => f.name)).not.toContain("frame");
});

test("what a servo drives, as links: the frame of its joint, or the foil of its flap; nothing for a thing that drives nothing", () => {
  expect(drivesOf(craft.tree, scene, "yaw_port")).toEqual([
    { id: "joints/yaw_port", name: "yaw_port", kind: "joint" },
  ]);
  expect(drivesOf(craft.tree, scene, "front_flap_port")).toEqual([
    { id: "parts/front_foil", name: "front_foil", kind: "foil" },
  ]);
  expect(drivesOf(craft.tree, scene, "rudder_port")).toEqual([]); // a part
  expect(drivesOf(craft.tree, null, "yaw_port")).toEqual([]); // no scene yet
  // a driven frame with no row in the tree is not a link
  expect(drivesOf([], scene, "yaw_port")).toEqual([]);
});

test("the mass on the frame of a part, as links to the rows of the mass items; none on a part of a frame with no point mass, none with no scene", () => {
  const massRecord = recorded("cat_mass");
  const massCraft = massRecord.filter((r) => r.message.type === "craft").at(-1)!
    .message as CraftMessage;
  const massScene = craftScene(
    massRecord.find((r) => r.message.type === "scene")!.message as SceneMessage,
  );
  const link = {
    id: "mass/rudder_mass_port",
    name: "rudder_mass_port",
    kind: "point_mass",
  };
  // the rudder and the elevator move with the frame rake_port
  expect(massOf(massCraft.tree, massScene, "rudder_port")).toEqual([link]);
  expect(massOf(massCraft.tree, massScene, "elevator_port")).toEqual([link]);
  expect(massOf(massCraft.tree, massScene, "front_foil")).toEqual([]);
  expect(massOf(massCraft.tree, null, "rudder_port")).toEqual([]);
  // the guide catamaran has no point mass
  expect(massOf(craft.tree, scene, "rudder_port")).toEqual([]);
  // a thing that is not a part of the scene: none
  expect(massOf(massCraft.tree, massScene, "rake_port")).toEqual([]);
});

test("the owner of a place inside a thing: the kind of the row of the place and the row of the thing (a flap and its foil)", () => {
  expect(ownerOf(craft.tree, "front_foil", "flaps.front_flap_port")).toEqual({
    kind: "flap",
    name: "front_foil",
    id: "parts/front_foil",
  });
  expect(ownerOf(craft.tree, "front_foil", null)).toBe(null);
  expect(ownerOf(craft.tree, "front_foil", "flaps.gone")).toBe(null);
  expect(ownerOf([], "front_foil", "flaps.front_flap_port")).toBe(null);
});

test("a piece tab (aft of cat_mass): the pivot of a frame in the axes of the piece with its written parent and signal; what a servo drives and the mass on the frame of a part, as links to the rows of the piece", () => {
  const massRecord = recorded("cat_mass");
  const massCraft = massRecord.filter((r) => r.message.type === "craft").at(-1)!
    .message as CraftMessage;
  const message = massRecord.find((r) => r.message.type === "scene")!
    .message as SceneMessage;
  const tab = sceneOfTab(message, massCraft, "aft")!;
  const aft = pieceCraft(
    massCraft,
    massCraft.pieces.find((p) => p.use === "aft")!,
  );
  const rake = tab.frames.find((f) => f.name === "rake")!;
  expect(frameFacts(rake, tab).map((f) => [f.name, f.text])).toEqual([
    ["parent", "yaw"],
    ["kind", "revolute"],
    ["pivot x, y, z (m, axes of the piece)", "-0.001815, 0, 0.05"],
    ["axis x, y, z (axes of the piece)", "0, 1, 0"],
    ["limits", "-4° to 6°"],
    ["signal", "rake.angle"],
  ]);
  for (const fact of frameFacts(rake, tab))
    expect(fact.name + fact.full).not.toContain("body axes");
  // the rudder: its written frame
  const rudder = tab.parts.find((p) => p.name === "piece.aft.rudder")!;
  expect(partFacts(rudder, tab).map((f) => [f.name, f.text])).toEqual([
    ["kind", "strut"],
    ["frame", "rake"],
  ]);
  expect(drivesOf(aft.tree, tab, "piece.aft.rake")).toEqual([
    { id: "piece/aft/joints/rake", name: "rake", kind: "joint" },
  ]);
  expect(massOf(aft.tree, tab, "piece.aft.rudder")).toEqual([
    {
      id: "piece/aft/mass/rudder_mass",
      name: "rudder_mass",
      kind: "point_mass",
    },
  ]);
});
