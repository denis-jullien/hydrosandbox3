import { expect, test } from "vitest";
import { Box3, DoubleSide, Vector3 } from "three/webgpu";
import { GRID_ORDER } from "./grid.ts";
import { WATER_ORDER, WATER_SIZES, WaterPlane, waterPlane } from "./water.ts";

/** The box of a craft in body axes: size 2 m (its largest side), centre (0, 0, 0.2). */
const CRAFT = new Box3(new Vector3(-1, -0.5, -0.2), new Vector3(1, 0.5, 0.6));
/** The calm water of a pose of the record `live_minipoc` (pitch 0.05 rad, 0.15 m down). */
const WATER = {
  normal: [0.05002211798545539, 0.0, 0.9987481102421417] as [
    number,
    number,
    number,
  ],
  offset_m: 0.15,
};

test("waterPlane: the point of the plane n · x = offset_m nearest to `about`, and the unit normal; a normal that is zero or not finite gives null", () => {
  const plane = waterPlane([0, 0, 2], 0.3, [1, 2, 3])!;
  expect(plane.unit).toEqual([0, 0, 1]);
  expect(plane.point).toEqual([1, 2, expect.closeTo(0.15, 12)]); // 2 z = 0.3
  const tilted = waterPlane(WATER.normal, WATER.offset_m, [0, 0, 0.2])!;
  const n = new Vector3(...WATER.normal);
  expect(n.dot(new Vector3(...tilted.point))).toBeCloseTo(WATER.offset_m, 12);
  // the point - about is along the normal: the nearest point
  const d = new Vector3(...tilted.point).sub(new Vector3(0, 0, 0.2));
  expect(d.clone().cross(n).length()).toBeCloseTo(0, 12);
  expect(waterPlane([0, 0, 0], 1, [0, 0, 0])).toBe(null);
  expect(waterPlane([0, Number.NaN, 1], 1, [0, 0, 0])).toBe(null);
  expect(waterPlane([0, 0, 1], Number.NaN, [0, 0, 0])).toBe(null);
});

test("the drawn water is on the plane n · x = offset_m, about the centre of the craft, with a size of WATER_SIZES craft sizes", () => {
  const water = new WaterPlane();
  water.fit(CRAFT);
  water.show(true);
  expect(water.group.visible).toBe(false); // no pose yet
  expect(water.place(WATER)).toBe(true);
  expect(water.place(WATER)).toBe(false); // no change
  expect(water.group.visible).toBe(true);
  water.group.updateMatrixWorld(true);
  const { mesh } = water;
  const at = mesh.geometry.getAttribute("position");
  const n = new Vector3(...WATER.normal);
  const point = new Vector3();
  const centre = new Vector3(
    ...waterPlane(WATER.normal, WATER.offset_m, [0, 0, 0.2])!.point,
  );
  let far = 0;
  for (let k = 0; k < at.count; k += 1) {
    point.fromBufferAttribute(at, k).applyMatrix4(mesh.matrixWorld);
    expect(n.dot(point)).toBeCloseTo(WATER.offset_m, 6);
    far = Math.max(far, point.distanceTo(centre));
  }
  expect(far).toBeCloseTo(WATER_SIZES * 2, 6);
  // a new box of the craft: a new place and size
  expect(water.fit(new Box3(new Vector3(0, 0, 0), new Vector3(4, 1, 1)))).toBe(
    true,
  );
  water.group.updateMatrixWorld(true);
  point.fromBufferAttribute(at, 1).applyMatrix4(mesh.matrixWorld);
  expect(n.dot(point)).toBeCloseTo(WATER.offset_m, 6);
});

test("with no pose, with the layer off, or with no craft the water is hidden", () => {
  const water = new WaterPlane();
  water.fit(CRAFT);
  water.place(WATER);
  expect(water.group.visible).toBe(false); // the layer is off until `show`
  expect(water.show(true)).toBe(true);
  expect(water.group.visible).toBe(true);
  expect(water.place(null)).toBe(true);
  expect(water.group.visible).toBe(false);
  water.place(WATER);
  expect(water.show(false)).toBe(true);
  expect(water.group.visible).toBe(false);
  water.show(true);
  expect(water.fit(new Box3())).toBe(true); // an empty box: no craft
  expect(water.group.visible).toBe(false);
  water.dispose();
});

test("the look: one flat colour, transparent, both sides, no depth write, pushed back in depth and drawn after the grid: no fight with the grid on the plane z = 0", () => {
  const water = new WaterPlane("#0a5cc2", 0.12);
  const material = water.mesh.material;
  expect(material.transparent).toBe(true);
  expect(material.opacity).toBe(0.12);
  expect(material.depthWrite).toBe(false);
  expect(material.side).toBe(DoubleSide);
  expect(material.polygonOffset).toBe(true);
  expect(material.polygonOffsetFactor).toBeGreaterThan(0);
  expect(water.mesh.renderOrder).toBe(WATER_ORDER);
  expect(WATER_ORDER).toBeGreaterThan(GRID_ORDER);
  expect(WATER_ORDER).toBeLessThan(0); // before the faint lofts
  expect(water.group.name).toBe("water");
  water.dispose();
});
