import { expect, test } from "vitest";
import type { CraftMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { placeOf } from "#lib/text/places.ts";
import {
  headerLines,
  kindOf,
  linkWords,
  placeWords,
  subjectOf,
} from "./shell.ts";
import { findNode } from "./tree.ts";

/** The last craft message of the recorded session of the guide catamaran. */
const craft = recorded()
  .map((r) => r.message)
  .filter((m): m is CraftMessage => m.type === "craft")
  .at(-1)!;

const NOTHING = { things: [], inside: null, group: null, gate: null };

/** A session with the recorded messages (no link). */
function played(): Session {
  const session = new Session();
  for (const { message } of recorded()) session.receive(message, {});
  return session;
}

test("nothing selected: no subject and no place", () => {
  expect(subjectOf(craft, NOTHING, null)).toBe(null);
  expect(subjectOf(null, { ...NOTHING, things: ["front_foil"] }, null)).toBe(
    null,
  );
  expect(placeWords(craft, [])).toBe(null);
  expect(placeWords(null, ["front_foil"])).toBe(null);
});

test("a thing: its name on the screen and the kind of its row; a reference has no prefix", () => {
  const selected = { ...NOTHING, things: ["front_foil"] };
  expect(subjectOf(craft, selected, null)).toEqual({
    thing: "front_foil",
    title: "front_foil",
    kind: "foil",
    inside: null,
  });
  expect(placeWords(craft, ["front_foil"])).toBe("cat.yaml:26");
  const reference = { ...NOTHING, things: ["references.planform"] };
  expect(subjectOf(craft, reference, null)).toEqual({
    thing: "references.planform",
    title: "planform",
    kind: "reference",
    inside: null,
  });
});

test("a thing of a piece: the place is the file and the line of the piece", () => {
  const at = placeOf("rudder_port", craft.things, craft.places)!;
  expect(at.file).toBe("aft.yaml");
  expect(placeWords(craft, ["rudder_port"])).toBe(`aft.yaml:${at.line}`);
  // the two copies of a pair from the text: the first thing that the craft has
  const pair = { ...NOTHING, things: ["no_such_thing", "elevator_stbd"] };
  expect(subjectOf(craft, pair, null)?.thing).toBe("elevator_stbd");
  // the place inside is of the first selected thing: not of the subject when the craft has
  // no first thing
  const away = { ...pair, inside: "flaps.no_such_flap" };
  expect(subjectOf(craft, away, null)).toEqual({
    thing: "elevator_stbd",
    title: "elevator_stbd",
    kind: "foil",
    inside: null,
  });
  expect(placeWords(craft, pair.things)).toMatch(/^aft\.yaml:\d+$/);
});

test("a flap: the subject is its foil (the crumb has the flap)", () => {
  const row = findNode(craft.tree, "parts/front_foil/flaps/front_flap_port")!;
  const selected = {
    ...NOTHING,
    things: ["front_foil"],
    inside: "flaps.front_flap_port",
  };
  expect(subjectOf(craft, selected, row)).toEqual({
    thing: "front_foil",
    title: "front_foil",
    kind: "flap",
    inside: "flaps.front_flap_port",
  });
});

test("the kind of a thing is the kind of its row (the icon of the server), not Thing.kind", () => {
  const tree = craft.tree;
  expect(craft.things.rudder_port.kind).toBe("part");
  expect(kindOf(tree, craft, "rudder_port", null)).toBe("strut");
  expect(kindOf(tree, craft, "front_foil", null)).toBe("foil");
  expect(kindOf(tree, craft, "front_foil", "flaps.front_flap_stbd")).toBe(
    "flap",
  );
  expect(kindOf(tree, craft, "frames.rake_port", null)).toBe("joint");
  expect(kindOf(tree, craft, "yaw_port", null)).toBe("servo");
  // a place inside that no row has: the row of the thing
  expect(kindOf(tree, craft, "front_foil", "flaps.no_such_flap")).toBe("foil");
  // a CAD group row holds its reference: the reference row comes first
  const cad = {
    ...findNode(tree, "references/planform")!,
    id: "references/planform/wing",
    icon: "cadgroup",
    children: [],
  };
  const withCad = tree.map((section) =>
    section.id !== "s/sources"
      ? section
      : {
          ...section,
          children: section.children.map((group) =>
            group.id !== "references"
              ? group
              : {
                  ...group,
                  children: group.children.map((file) => ({
                    ...file,
                    children: [cad],
                  })),
                },
          ),
        },
  );
  expect(kindOf(withCad, craft, "references.planform", null)).toBe("reference");
  // a thing with no row: the kind of the thing
  expect(kindOf([], craft, "rudder_port", null)).toBe("part");
});

test("a group and a value: the label and the kind of the row; no thing, no place", () => {
  const parts = findNode(craft.tree, "parts")!;
  expect(subjectOf(craft, { ...NOTHING, group: "parts" }, parts)).toEqual({
    thing: null,
    title: "Parts",
    kind: "group",
    inside: null,
  });
  const value = findNode(craft.tree, "values/beam_m")!;
  expect(
    subjectOf(craft, { ...NOTHING, group: "values", inside: "beam_m" }, value),
  ).toEqual({ thing: null, title: "beam_m", kind: "value", inside: "beam_m" });
  // a group that the tree has no row for: its key, and no kind
  expect(subjectOf(craft, { ...NOTHING, group: "parts" }, null)).toEqual({
    thing: null,
    title: "parts",
    kind: null,
    inside: null,
  });
});

test("a gate: the label and the kind of its row", () => {
  const row = findNode(craft.tree, "mesh/ring_aspect")!;
  expect(subjectOf(craft, { ...NOTHING, gate: "ring_aspect" }, row)).toEqual({
    thing: null,
    title: "ring_aspect",
    kind: "gate",
    inside: null,
  });
});

test("the words of the link: good, lost, connecting", () => {
  expect(linkWords({ lost: false, link: "open" })).toBe("link good");
  expect(linkWords({ lost: false, link: "connecting" })).toBe("connecting");
  expect(linkWords({ lost: false, link: "closed" })).toBe("connecting");
  // lost stays until the session of the next link: an open socket is not yet a good link
  expect(linkWords({ lost: true, link: "closed" })).toBe("no link");
  expect(linkWords({ lost: true, link: "open" })).toBe("no link");
});

test("the lines of the header: none for a good session with a view", () => {
  const session = played();
  session.backend = "Back end: WebGL2 (asked by the page parameter)";
  expect(headerLines(session)).toEqual([]);
  session.backend = "Back end: starting";
  expect(headerLines(session)).toEqual([]);
});

test("the lines of the header: a lost link, then a view that did not start", () => {
  const session = played();
  session.lost = true;
  session.link = "closed";
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
  ]);
  session.backend = "The 3-D view did not start: no WebGL2";
  expect(headerLines(session)).toEqual([
    { sign: "⚠", text: "no link to the server (trying again)" },
    { sign: "✗", text: "The 3-D view did not start: no WebGL2" },
  ]);
});
