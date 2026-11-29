import { expect, test } from "vitest";
import type { CraftMessage, SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import {
  displayName,
  formatNumber,
  frameFacts,
  keyRows,
  placeOf,
} from "./thing.ts";

const record = recorded();
const craft = record.filter((r) => r.message.type === "craft").at(-1)!
  .message as CraftMessage;
const scene = record.find((r) => r.message.type === "scene")!
  .message as SceneMessage;

test("the place of a thing: the place of its key in the file of its piece", () => {
  // rudder_port is the port copy of the piece aft: its key is parts.rudder in aft.yaml
  const place = placeOf(craft.places, craft.things.rudder_port);
  expect(place).toMatchObject({ file: "aft.yaml", piece: "aft" });
  expect(place!.path).toEqual(["parts", "rudder"]);
  const foil = placeOf(craft.places, craft.things.front_foil);
  expect(foil).toMatchObject({ file: "cat.yaml", piece: null, line: 26 });
  // a thing whose key has no place
  expect(
    placeOf(craft.places, { ...craft.things.front_foil, key: ["no", "such"] }),
  ).toBe(null);
});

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
  const facts = frameFacts(rake);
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
  const body = frameFacts(scene.frames[0]);
  expect(body.map((f) => [f.name, f.text])).toEqual([
    ["parent", "none"],
    ["kind", "no joint"],
    ["pivot x, y, z (m, body axes)", "0, 0, 0"],
  ]);
});

test("the keys of a thing: the defaults are marked with the word default, a formula shows its result", () => {
  const rows = keyRows(craft.things.rudder_port.keys);
  expect(rows.at(-1)).toEqual({
    key: "from.incidence_deg",
    text: "0.0",
    mark: "default",
  });
  expect(rows[0]).toEqual({ key: "kind", text: "strut", mark: null });
  expect(
    keyRows([
      { key: "y", text: "beam_m / 2", origin: "formula", result: 0.47 },
    ]),
  ).toEqual([{ key: "y", text: "beam_m / 2 = 0.47", mark: "formula" }]);
});

test("the name of a thing on the screen", () => {
  expect(displayName("frames.rake_port")).toBe("rake_port");
  expect(displayName("references.planform")).toBe("planform");
  expect(displayName("rudder_port")).toBe("rudder_port");
});
