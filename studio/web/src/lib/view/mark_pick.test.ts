import { expect, test } from "vitest";
import { Ray, Vector3 } from "three/webgpu";
import { BODY, type SceneMessage } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { craftScene } from "./tab_scene.ts";
import { pickDistance } from "./mark_pick.ts";
import { ballRadius } from "./mark_shapes.ts";
import { CG_DISC_PX, MassMarks, PUCK_PX } from "./mass_marks.ts";

const scene = craftScene(
  recorded("cat_mass").find((r) => r.message.type === "scene")!
    .message as SceneMessage,
);

test("the pick of a mark: a ray through the ball gives its near side; a ray that misses gives null", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const mass = scene.point_masses[1];
  const r = ballRadius(mass.mass_kg, scene.mass!.total.mass_kg, 2);
  const [x, y, z] = mass.position_m;
  const ray = new Ray(new Vector3(x, y - 1, z), new Vector3(0, 1, 0));
  const pick = marks.picks.get(mass.name)!;
  expect(pickDistance(ray, pick, () => 0.001)).toBeCloseTo(1 - r, 6);
  const away = new Ray(new Vector3(x + 1, y - 1, z), new Vector3(0, 1, 0));
  expect(pickDistance(away, pick, () => 0.001)).toBe(null);
  marks.dispose();
});

test("the discs of the centre of gravity and the puck are picked by their size on the screen", () => {
  const marks = new MassMarks();
  marks.sync(scene, 2);
  marks.group.updateMatrixWorld(true);
  const [x, y, z] = scene.mass!.total.cg_m;
  // only the disc of the total: the rings are far, the hollow disc is under it
  const pick = {
    frame: marks.picks.get(BODY)!.frame,
    shapes: marks.picks.get(BODY)!.shapes.slice(0, 1),
  };
  expect(pick.shapes[0]).toEqual({
    kind: "facing",
    centre: scene.mass!.total.cg_m,
    radius_px: CG_DISC_PX,
  });
  for (const pixel of [0.001, 0.01]) {
    const at = (px: number) =>
      new Ray(new Vector3(x + px * pixel, y - 1, z), new Vector3(0, 1, 0));
    expect(pickDistance(at(0.8 * CG_DISC_PX), pick, () => pixel)).toBeCloseTo(
      1,
      6,
    );
    expect(pickDistance(at(1.2 * CG_DISC_PX), pick, () => pixel)).toBe(null);
  }
  const radar = scene.radars[0];
  expect(marks.picks.get(radar.name)!.shapes).toEqual([
    { kind: "facing", centre: radar.position_m, radius_px: PUCK_PX },
  ]);
  marks.dispose();
});
