import { expect, test } from "vitest";
import { recordedOf } from "#lib/testing/record.ts";
import { craftScene } from "./sets.ts";
import {
  basis,
  project,
  START_VIEW,
  type Vec3,
  type ViewState,
} from "./camera.ts";
import { LINE_STYLES } from "./lines.ts";
import {
  AXIS_LENGTH_M,
  axisSegments,
  hingeSegments,
  PIVOT_PX,
  SceneMarks,
} from "./marks.ts";

const scene = craftScene(recordedOf("minipoc", "scene"));
/** The colours of the marks (the page gives the tokens of theme.css). */
const COLOURS = {
  frame: "#10151c",
  hinge: "#cc3311",
  chosen: "#1c58c7",
  casing: "#ffffff",
};

test("a frame: a revolute axis of 0.1 m through its pivot, in body axes; a frame with no joint has none", () => {
  const rake = scene.frames.find((f) => f.name === "rake_port")!;
  expect(rake.kind).toBe("joint"); // the word of the server for a revolute joint
  const axis = Array.from(axisSegments(rake));
  const [px, py, pz] = rake.pivot;
  [px, py - AXIS_LENGTH_M / 2, pz, px, py + AXIS_LENGTH_M / 2, pz].forEach(
    (v, k) => expect(axis[k]).toBeCloseTo(v, 6),
  );
  expect(axisSegments(scene.frames[0]).length).toBe(0);
});

test("the pivot mark has the same size on the screen at each distance: its arms are PIVOT_PX pixels", () => {
  const marks = new SceneMarks(COLOURS);
  marks.sync(scene);
  const window = { w: 1600, h: 900 };
  const rake = scene.frames.find((f) => f.name === "rake_port")!;
  const atView = [rake.pivot[0], -rake.pivot[1], -rake.pivot[2]] as const;
  for (const ortho of [false, true]) {
    for (const d of [1, 10]) {
      const view: ViewState = {
        ...START_VIEW,
        ortho,
        orthoHeight: d,
        target: atView,
        position: [atView[0] + d, atView[1], atView[2]],
      };
      marks.scalePivots(view, window);
      const cross = marks.pivot("rake_port")!;
      const arm = cross.scale.x; // metres: the cross is a unit cross scaled
      const { right } = basis(view);
      const end = atView.map((v, k) => v + right[k] * arm) as unknown as Vec3;
      const a = project(atView, view, window);
      const b = project(end, view, window);
      expect(Math.hypot(b.x - a.x, b.y - a.y)).toBeCloseTo(PIVOT_PX, 6);
    }
  }
  marks.dispose();
});

test("the hinge lines of a part: one segment from hinge_a to hinge_b for each flap", () => {
  const foil = scene.parts.find((p) => p.name === "front_foil")!;
  const segments = hingeSegments(foil);
  expect(segments.length).toBe(2 * 6);
  expect(Array.from(segments.subarray(0, 6))).toEqual(
    Array.from(
      new Float32Array([...foil.flaps[0].hinge_a, ...foil.flaps[0].hinge_b]),
    ),
  );
  const rudder = scene.parts.find((p) => p.name === "rudder_port")!;
  expect(hingeSegments(rudder).length).toBe(0);
});

test("the hinge line of a selected flap is a selected mark: wider than a hinge, in the selection colour on a light casing under it", () => {
  const marks = new SceneMarks({
    ...COLOURS,
    chosen: "#123456",
    casing: "#fedcba",
  });
  marks.sync(scene);
  const [casing, line] = marks.flaps.get("flap_port")!.children as unknown as {
    material: { color: { getHexString(): string }; linewidth: number };
    renderOrder: number;
  }[];
  expect(line.material.color.getHexString()).toBe("123456");
  expect(casing.material.color.getHexString()).toBe("fedcba");
  expect(line.material.linewidth).toBeGreaterThan(LINE_STYLES.hinge.width);
  expect(casing.material.linewidth).toBeGreaterThan(line.material.linewidth);
  expect(casing.renderOrder).toBeLessThan(line.renderOrder); // the casing is under it
  marks.dispose();
});

test("the marks follow the scene: one object for each frame and for each part with flaps", () => {
  const marks = new SceneMarks(COLOURS);
  expect(marks.sync(scene)).toBe(true);
  expect([...marks.frames.keys()]).toEqual(scene.frames.map((f) => f.name));
  expect([...marks.hinges.keys()]).toEqual(["front_foil"]);
  // the hinge line of each flap in the colour of the selection, by the name of the flap
  expect([...marks.flaps.keys()]).toEqual(["flap_port", "flap_stbd"]);
  // the hinge lines are in a group of their own (the page moves it with the arrays)
  expect(marks.group.children.length).toBe(scene.frames.length);
  expect(marks.hingeGroup.children.length).toBe(1 + 2);
  expect(marks.sync(scene)).toBe(false); // the same scene: no change
  expect(marks.sync(null)).toBe(true);
  expect(marks.group.children.length).toBe(0);
  expect(marks.hingeGroup.children.length).toBe(0);
  marks.dispose();
});
