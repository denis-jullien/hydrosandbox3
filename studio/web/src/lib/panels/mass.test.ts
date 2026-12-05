import { expect, test } from "vitest";
import { BODY } from "#lib/link/protocol.ts";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene } from "#lib/view/sets.ts";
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

// the steps before the change of the mass by the parameters card: the body has its 12 kg
const tree = recordedOf("small", "tree", 5).nodes;
const message = recordedOf("small", "scene", 5);
const scene = craftScene(message);

test("the ledger of the small craft: the body, then the point mass, then the totals of the scene", () => {
  const ledger = ledgerOf(scene, massRows(tree));
  expect(ledger.items.map((row) => [row.thing, row.label, row.kind])).toEqual([
    [BODY, "body", "body"],
    ["ballast", "ballast", "point_mass"],
  ]);
  const [body, ballast] = ledger.items;
  expect(body.mass_kg).toBe(12);
  expect(body.at_m).toEqual(message.mass.body.cg_m);
  // the body is on the root frame of the scene
  expect(body.frame).toBe("body");
  expect([ballast.mass_kg, ballast.at_m, ballast.frame]).toEqual([
    2,
    [0.1, 0, -0.2],
    "body",
  ]);
  // the totals are those of the scene, with its axes and radii
  expect(ledger.total).toEqual(message.mass.total);
  expect(ledger.total!.mass_kg).toBe(14);
});

test("the kind of an item of the ledger is the icon of its row; only the card of a point mass says that it has no inertia of its own", () => {
  // a row of Mass of a kind that is not a point mass (a kind that the server may add)
  const rows = massRows(tree).map((row) =>
    row.thing === "ballast" ? { ...row, icon: "other" } : row,
  );
  const ledger = ledgerOf(scene, rows);
  expect(ledger.items.map((row) => row.kind)).toEqual(["body", "other"]);
  expect(thingTotals(ledger, "ballast")).toEqual({
    total: ledger.total,
    point: false,
  });
  // its numbers still come from the scene, by name
  expect(ledger.items[1].mass_kg).toBe(2);
  // each item keeps the id of its row in the tree
  expect(ledger.items.map((row) => row.id)).toEqual([
    "mass/body",
    "mass/ballast",
  ]);
  const own = ledgerOf(scene, massRows(tree));
  expect(thingTotals(own, "ballast")).toEqual({
    total: own.total,
    point: true,
  });
  expect(thingTotals(own, BODY)!.point).toBe(false);
  // a thing that is not an item of the ledger has no totals
  expect(thingTotals(own, "wing")).toBeNull();
});

test("the card of Mass says that a point mass has no inertia of its own only when the ledger has a point mass", () => {
  expect(POINT_MASS_NOTE).toBe("A point mass has no inertia of its own.");
  expect(hasPointMass(ledgerOf(scene, massRows(tree)))).toBe(true);
  // the MiniPOC has no point mass
  const minipoc = recordedOf("minipoc", "tree").nodes;
  const minipocScene = craftScene(recordedOf("minipoc", "scene"));
  expect(hasPointMass(ledgerOf(minipocScene, massRows(minipoc)))).toBe(false);
  // with no scene the items are the rows of the tree
  expect(hasPointMass(ledgerOf(null, massRows(tree)))).toBe(true);
});

test("the total of the ledger is read from the message, not summed in the page", () => {
  const other = craftScene({
    ...message,
    mass: { ...message.mass, total: { ...message.mass.total, mass_kg: 5 } },
  });
  expect(ledgerOf(other, massRows(tree)).total!.mass_kg).toBe(5);
});

test("the ledger of the MiniPOC: the body only, and the total is the body", () => {
  const minipoc = recordedOf("minipoc", "scene");
  const ledger = ledgerOf(
    craftScene(minipoc),
    massRows(recordedOf("minipoc", "tree").nodes),
  );
  expect(ledger.items).toEqual([
    {
      id: "mass/body",
      thing: BODY,
      label: "body",
      kind: "body",
      mass_kg: 55.54,
      at_m: minipoc.mass.body.cg_m,
      frame: "body",
    },
  ]);
  expect(ledger.total!.mass_kg).toBe(ledger.items[0].mass_kg);
});

test("the ledger with no scene: the rows of the tree with no number, and no total", () => {
  const ledger = ledgerOf(null, massRows(tree));
  expect(ledger.total).toBeNull();
  expect(ledger.items.length).toBe(2);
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
  // a row of the tree that the scene does not have gets no number
  const thin = craftScene({ ...message, point_masses: [] });
  const items = ledgerOf(thin, massRows(tree)).items;
  expect(items.map((row) => row.mass_kg)).toEqual([12, null]);
});

test("the mass on the frame of the body is the point mass; on the frame rake there is none", () => {
  expect(massOn(scene, "body")).toEqual([
    {
      id: null,
      thing: "ballast",
      label: "ballast",
      kind: "point_mass",
      mass_kg: 2,
      at_m: [0.1, 0, -0.2],
      frame: "body",
    },
  ]);
  expect(massOn(scene, "rake")).toEqual([]);
  expect(massOn(null, "body")).toEqual([]);
});

test("the numbers of the ledger: a mass with 3 decimals and kg, a length with 4 decimals, an inertia with 4 significant digits; no number is a dash with no unit", () => {
  expect(massText(71.10000000000001)).toBe("71.100 kg");
  expect(massText(0.4)).toBe("0.400 kg");
  expect(metresText(-0.8347803553619317)).toBe("-0.8348");
  expect(metresText(0.3657319097736407)).toBe("0.3657");
  // a zero with a sign, or a number that rounds to zero, has no sign
  expect(metresText(-0)).toBe("0.0000");
  expect(metresText(-0.00001)).toBe("0.0000");
  const scale = 11.28993672504629; // the largest term of an inertia of a catamaran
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
    3.0343,
    4,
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
  const ledger = ledgerOf(scene, massRows(tree));
  expect(rowName(ledger.items[0])).toBe(
    "body: mass 12.000 kg, place x 0.0000, y 0.0000, z -0.1000 m, frame body",
  );
  expect(rowName(ledger.items[1])).toBe(
    "ballast: mass 2.000 kg, place x 0.1000, y 0.0000, z -0.2000 m, frame body",
  );
  // with no scene the row has no number: the name says so
  const empty = ledgerOf(null, massRows(tree));
  expect(rowName(empty.items[0])).toBe("body: no mass, no place, no frame");
});
