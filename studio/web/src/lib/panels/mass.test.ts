import { expect, test } from "vitest";
import {
  BODY,
  type CraftMessage,
  type SceneMessage,
} from "#lib/link/protocol.ts";
import { minipocScene, recordedCraft } from "#lib/testing/crafts.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  inertiaText,
  ledgerOf,
  massOn,
  massRows,
  massText,
  metresText,
} from "./mass.ts";

const record = recorded("cat_mass");
const craft = record.filter((r) => r.message.type === "craft").at(-1)!
  .message as CraftMessage;
const scene = record.find((r) => r.message.type === "scene")!
  .message as SceneMessage;

test("the ledger of cat_mass: the body, then the two rudder masses, then the total of the message", () => {
  const ledger = ledgerOf(scene, massRows(craft.tree));
  expect(ledger.items.map((row) => [row.thing, row.label, row.kind])).toEqual([
    [BODY, "body", "body"],
    ["rudder_mass_stbd", "rudder_mass_stbd", "point_mass"],
    ["rudder_mass_port", "rudder_mass_port", "point_mass"],
  ]);
  const [body, stbd, port] = ledger.items;
  expect(body.mass_kg).toBe(70.3);
  expect(body.at_m).toEqual(scene.mass.body.cg_m);
  // the body is on the root frame of the scene
  expect(body.frame).toBe("body");
  expect([stbd.mass_kg, stbd.frame]).toEqual([0.4, "rake_stbd"]);
  expect([port.mass_kg, port.frame]).toEqual([0.4, "rake_port"]);
  // a point mass of a mirrored piece: two places that mirror in y
  expect(stbd.at_m![1]).toBeGreaterThan(0);
  expect(port.at_m).toEqual([stbd.at_m![0], -stbd.at_m![1], stbd.at_m![2]]);
  // the total is the total of the message, with its axes and radii
  expect(ledger.total).toEqual(scene.mass.total);
  expect(ledger.total!.mass_kg).toBeCloseTo(71.1, 12);
  expect(ledger.total!.cg_m![1]).toBe(0);
});

test("the total of the ledger is read from the message, not summed in the page", () => {
  const other: SceneMessage = {
    ...scene,
    mass: { ...scene.mass, total: { ...scene.mass.total, mass_kg: 5 } },
  };
  expect(ledgerOf(other, massRows(craft.tree)).total!.mass_kg).toBe(5);
});

test("the ledger of the MiniPOC: the body only, and the total is the body", () => {
  const minipoc = minipocScene();
  const ledger = ledgerOf(minipoc.scene, massRows(minipoc.craft.tree));
  expect(ledger.items).toEqual([
    {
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
  const thin: SceneMessage = { ...scene, point_masses: [] };
  const ledger = ledgerOf(thin, massRows(craft.tree));
  expect(ledger.items.map((row) => row.mass_kg)).toEqual([70.3, null, null]);
});

test("the mass on the frame of a rudder is its rudder mass; on the body of cat_mass there is none", () => {
  expect(massOn(scene, "rake_port")).toEqual([
    {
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

test("the numbers of the ledger: a mass with 3 decimals and kg, a length with 4 decimals, an inertia with 4 significant digits; no number is a dash", () => {
  expect(massText(71.10000000000001)).toBe("71.100 kg");
  expect(massText(0.4)).toBe("0.400 kg");
  expect(metresText(-0.8347803553619317)).toBe("-0.8348");
  expect(metresText(0.3657319097736407)).toBe("0.3657");
  // a zero with a sign, or a number that rounds to zero, has no sign
  expect(metresText(-0)).toBe("0.0000");
  expect(metresText(-0.00001)).toBe("0.0000");
  expect(inertiaText(9.528269163717862)).toBe("9.528");
  expect(inertiaText(11.28993672504629)).toBe("11.29");
  expect(inertiaText(0.15939576962744775)).toBe("0.1594");
  expect(inertiaText(0)).toBe("0.000");
  for (const format of [massText, metresText, inertiaText]) {
    expect(format(null)).toBe("–");
    expect(format(Number.NaN)).toBe("–");
  }
});
