import { expect, test } from "vitest";
import {
  BODY,
  type CraftMessage,
  type SceneMessage,
} from "#lib/link/protocol.ts";
import { minipocScene, recordedCraft } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import { craftScene, sceneOfTab } from "#lib/view/tab_scene.ts";
import {
  inertiaScale,
  inertiaText,
  ledgerOf,
  massOn,
  massRows,
  massText,
  metresText,
  hasPointMass,
  NO_NUMBER,
  POINT_MASS_NOTE,
  rowName,
  thingTotals,
} from "./mass.ts";

const record = recorded("cat_mass");
const craft = record.filter((r) => r.message.type === "craft").at(-1)!
  .message as CraftMessage;
const message = record.find((r) => r.message.type === "scene")!
  .message as SceneMessage;
const scene = craftScene(message);

test("the ledger of cat_mass: the body, then the two rudder masses, then the total of the message", () => {
  const ledger = ledgerOf(scene, massRows(craft.tree));
  expect(ledger.items.map((row) => [row.thing, row.label, row.kind])).toEqual([
    [BODY, "body", "body"],
    ["rudder_mass_stbd", "rudder_mass_stbd", "point_mass"],
    ["rudder_mass_port", "rudder_mass_port", "point_mass"],
  ]);
  const [body, stbd, port] = ledger.items;
  expect(body.mass_kg).toBe(70.3);
  expect(body.at_m).toEqual(message.mass.body.cg_m);
  // the body is on the root frame of the scene
  expect(body.frame).toBe("body");
  expect([stbd.mass_kg, stbd.frame]).toEqual([0.4, "rake_stbd"]);
  expect([port.mass_kg, port.frame]).toEqual([0.4, "rake_port"]);
  // a point mass of a mirrored piece: two places that mirror in y
  expect(stbd.at_m![1]).toBeGreaterThan(0);
  expect(port.at_m).toEqual([stbd.at_m![0], -stbd.at_m![1], stbd.at_m![2]]);
  // the total is the total of the message, with its axes and radii
  expect(ledger.total).toEqual(message.mass.total);
  expect(ledger.total!.mass_kg).toBeCloseTo(71.1, 12);
  expect(ledger.total!.cg_m![1]).toBe(0);
});

test("the kind of an item of the ledger is the icon of its row; only the card of a point mass says that it has no inertia of its own", () => {
  // a row of Mass of a kind that is not a point mass (a kind that the server may add)
  const rows = massRows(craft.tree).map((row) =>
    row.thing === "rudder_mass_port" ? { ...row, icon: "other" } : row,
  );
  const ledger = ledgerOf(scene, rows);
  expect(ledger.items.map((row) => row.kind)).toEqual([
    "body",
    "point_mass",
    "other",
  ]);
  expect(thingTotals(ledger, "rudder_mass_port")).toEqual({
    total: ledger.total,
    point: false,
  });
  // its numbers still come from the scene, by name
  expect(ledger.items[2].mass_kg).toBe(0.4);
  // each item keeps the id of its row in the tree
  expect(ledger.items.map((row) => row.id)).toEqual([
    "mass/body",
    "mass/rudder_mass_stbd",
    "mass/rudder_mass_port",
  ]);
  expect(thingTotals(ledger, "rudder_mass_stbd")).toEqual({
    total: ledger.total,
    point: true,
  });
  expect(thingTotals(ledger, BODY)!.point).toBe(false);
  // a thing that is not an item of the ledger has no totals
  expect(thingTotals(ledger, "front_foil")).toBeNull();
});

test("the card of Mass says that a point mass has no inertia of its own only when the ledger has a point mass", () => {
  expect(POINT_MASS_NOTE).toBe("A point mass has no inertia of its own.");
  expect(hasPointMass(ledgerOf(scene, massRows(craft.tree)))).toBe(true);
  // the guide catamaran has no point mass
  const cat = recorded("cat");
  const catCraft = cat.filter((r) => r.message.type === "craft").at(-1)!
    .message as CraftMessage;
  const catScene = cat.find((r) => r.message.type === "scene")!
    .message as SceneMessage;
  expect(
    hasPointMass(ledgerOf(craftScene(catScene), massRows(catCraft.tree))),
  ).toBe(false);
  // with no scene the items are the rows of the tree
  expect(hasPointMass(ledgerOf(null, massRows(craft.tree)))).toBe(true);
});

test("the total of the ledger is read from the message, not summed in the page", () => {
  const other = craftScene({
    ...message,
    mass: { ...message.mass, total: { ...message.mass.total, mass_kg: 5 } },
  });
  expect(ledgerOf(other, massRows(craft.tree)).total!.mass_kg).toBe(5);
});

test("the ledger of the MiniPOC: the body only, and the total is the body", () => {
  const minipoc = minipocScene();
  const ledger = ledgerOf(
    craftScene(minipoc.scene),
    massRows(minipoc.craft.tree),
  );
  expect(ledger.items).toEqual([
    {
      id: "mass/body",
      thing: BODY,
      label: "body",
      kind: "body",
      mass_kg: 71.1,
      at_m: [0, 0, 0],
      frame: "body",
    },
  ]);
  expect(ledger.total!.mass_kg).toBe(ledger.items[0].mass_kg);
  expect(ledger.total!.cg_m).toEqual(ledger.items[0].at_m);
  expect(ledger.total!.inertia_cg_kgm2).toEqual(
    minipoc.scene.mass.body.inertia_cg_kgm2,
  );
});

test("the ledger with no scene: the rows of the tree with no number, and no total", () => {
  for (const name of ["mistake_key", "cat_mass"] as const) {
    const tree = recordedCraft(name).craft.tree;
    const ledger = ledgerOf(null, massRows(tree));
    expect(ledger.total).toBeNull();
    expect(ledger.items.length).toBe(name === "cat_mass" ? 3 : 1);
    expect(ledger.items[0]).toEqual({
      id: "mass/body",
      thing: BODY,
      label: "body",
      kind: "body",
      mass_kg: null,
      at_m: null,
      frame: null,
    });
    for (const row of ledger.items) {
      expect([row.mass_kg, row.at_m, row.frame]).toEqual([null, null, null]);
    }
  }
  // a row of the tree that the scene does not have gets no number
  const thin = craftScene({ ...message, point_masses: [] });
  const ledger = ledgerOf(thin, massRows(craft.tree));
  expect(ledger.items.map((row) => row.mass_kg)).toEqual([70.3, null, null]);
});

test("the mass on the frame of a rudder is its rudder mass; on the body of cat_mass there is none", () => {
  expect(massOn(scene, "rake_port")).toEqual([
    {
      id: null,
      thing: "rudder_mass_port",
      label: "rudder_mass_port",
      kind: "point_mass",
      mass_kg: 0.4,
      at_m: scene.point_masses[1].position_m,
      frame: "rake_port",
    },
  ]);
  expect(massOn(scene, "rake_stbd").map((row) => row.thing)).toEqual([
    "rudder_mass_stbd",
  ]);
  expect(massOn(scene, "body")).toEqual([]);
  expect(massOn(null, "rake_port")).toEqual([]);
});

test("the numbers of the ledger: a mass with 3 decimals and kg, a length with 4 decimals, an inertia with 4 significant digits; no number is a dash with no unit", () => {
  expect(massText(71.10000000000001)).toBe("71.100 kg");
  expect(massText(0.4)).toBe("0.400 kg");
  expect(metresText(-0.8347803553619317)).toBe("-0.8348");
  expect(metresText(0.3657319097736407)).toBe("0.3657");
  // a zero with a sign, or a number that rounds to zero, has no sign
  expect(metresText(-0)).toBe("0.0000");
  expect(metresText(-0.00001)).toBe("0.0000");
  const scale = 11.28993672504629; // the largest term of the inertia of cat_mass
  expect(inertiaText(9.528269163717862, scale)).toBe("9.528");
  expect(inertiaText(11.28993672504629, scale)).toBe("11.29");
  expect(inertiaText(0.15939576962744775, scale)).toBe("0.1594");
  expect(inertiaText(-0.15939576962744775, scale)).toBe("-0.1594");
  for (const format of [massText, metresText]) {
    expect(format(null)).toBe(NO_NUMBER);
    expect(format(Number.NaN)).toBe(NO_NUMBER);
  }
  expect(inertiaText(null, scale)).toBe(NO_NUMBER);
  expect(inertiaText(Number.NaN, scale)).toBe(NO_NUMBER);
  expect(inertiaText(1, null)).toBe(NO_NUMBER); // no scale: the matrix has no number
  expect(NO_NUMBER).toBe("–");
});

test("a term of an inertia shows in plain digits, never with an exponent; a term that is zero within the precision of the matrix shows as 0", () => {
  // a matrix with terms of about 10: two more decimals than its largest term has
  const scale = 11.29;
  expect(inertiaText(0, scale)).toBe("0");
  expect(inertiaText(-0, scale)).toBe("0");
  expect(inertiaText(1e-17, scale)).toBe("0"); // noise of the sum
  expect(inertiaText(-3e-9, scale)).toBe("0");
  expect(inertiaText(0.00004, scale)).toBe("0"); // under half a unit of the last decimal
  expect(inertiaText(0.00123456, scale)).toBe("0.0012"); // 4 decimals at most here
  expect(inertiaText(-0.00123456, scale)).toBe("-0.0012");
  // large terms: whole numbers, 4 significant digits, no exponent
  expect(inertiaText(12345.678, 12345.678)).toBe("12350");
  expect(inertiaText(123456789, 123456789)).toBe("123500000");
  expect(inertiaText(0.4, 12345.678)).toBe("0.40"); // two more decimals than 12350 has
  expect(inertiaText(0.004, 12345.678)).toBe("0");
  // a small craft: the scale is small, the terms keep their digits
  expect(inertiaText(0.000123456, 0.000123456)).toBe("0.0001235");
  expect(inertiaText(1e-17, 0.000123456)).toBe("0");
  for (const text of [
    inertiaText(1e21, 1e21),
    inertiaText(1e-9, 1e-9),
    inertiaText(5e-7, 2e-6),
  ])
    expect(text).toMatch(/^-?\d+(\.\d+)?$/);
});

test("the scale of an inertia is its largest term without its sign; null with no finite term", () => {
  expect(
    inertiaScale([
      [9.528, 1e-17, 0.1594],
      [1e-17, -11.29, 0],
      [0.1594, 0, 10.93],
    ]),
  ).toBe(11.29);
  expect(inertiaScale(message.mass.total.inertia_cg_kgm2)).toBeCloseTo(
    11.29,
    2,
  );
  expect(inertiaScale(null)).toBe(null);
  expect(
    inertiaScale([
      [Number.NaN, 0, 0],
      [0, 0, 0],
      [0, 0, 0],
    ]),
  ).toBe(0);
});

test("the name of a row of the ledger for a screen reader says each number with its label", () => {
  const ledger = ledgerOf(scene, massRows(craft.tree));
  expect(rowName(ledger.items[0])).toBe(
    "body: mass 70.300 kg, place x 0.0000, y 0.0000, z 0.0000 m, frame body",
  );
  expect(rowName(ledger.items[2])).toBe(
    "rudder_mass_port: mass 0.400 kg, place x -0.8348, y -0.3815, z 0.2414 m, frame rake_port",
  );
  // with no scene the row has no number: the name says so
  const empty = ledgerOf(null, massRows(craft.tree));
  expect(rowName(empty.items[0])).toBe("body: no mass, no place, no frame");
});

test("the ledger of the piece aft: its point mass under its written name, with the numbers of the scene of the piece and no total", () => {
  const aft = craft.pieces.find((p) => p.use === "aft")!;
  const ledger = ledgerOf(
    sceneOfTab(message, craft, "aft"),
    massRows(aft.tree),
  );
  expect(ledger.total).toBe(null);
  expect(ledger.items).toEqual([
    {
      id: "piece/aft/mass/rudder_mass",
      thing: "piece.aft.rudder_mass",
      label: "rudder_mass",
      kind: "point_mass",
      mass_kg: 0.4,
      at_m: scene.pieces.aft.point_masses[0].position_m,
      frame: "rake",
    },
  ]);
  // in the axes of the piece: not the place in body axes
  const [, stbd] = ledgerOf(scene, massRows(craft.tree)).items;
  expect(ledger.items[0].at_m).not.toEqual(stbd.at_m);
  // with no scene: no number
  expect(ledgerOf(null, massRows(aft.tree)).items[0].mass_kg).toBe(null);
});
