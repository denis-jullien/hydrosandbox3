import { expect, test } from "vitest";
import type { InterleavedBufferAttribute } from "three/webgpu";
import { disposePart, latticeObject, partObjects } from "./parts.ts";
import { referenceObjects } from "./references.ts";
import type {
  Arrays,
  LatticeArrays,
  PartArrays,
  ReferenceArrays,
  ReferenceRead,
} from "#lib/link/protocol.ts";
import { madeLattices, madeReference } from "#lib/testing/made.ts";
import { recorded, recordedOf } from "#lib/testing/record.ts";

/** The typed arrays of a recorded message, by name. */
function arraysOf(
  message: { arrays: { name: string; dtype: string }[] },
  frames: ArrayBuffer[],
) {
  const arrays: Arrays = {};
  message.arrays.forEach((entry, index) => {
    arrays[entry.name] =
      entry.dtype === "f4"
        ? new Float32Array(frames[index])
        : new Uint32Array(frames[index]);
  });
  return arrays;
}

const record = recorded("small");
const scene = recordedOf("small", "scene");
const parts = new Map(
  record.flatMap(({ message, frames }) =>
    message.type === "part"
      ? [
          [
            message.name,
            arraysOf(message, frames) as unknown as PartArrays,
          ] as const,
        ]
      : [],
  ),
);

test("the record gives one part object for each part of the scene, with no lattice", () => {
  const objects = scene.parts.map((part) =>
    partObjects(part, parts.get(part.name)!),
  );
  expect(objects).toHaveLength(4);
  for (const [index, { loft, lattice, outlines }] of objects.entries()) {
    const name = scene.parts[index].name;
    expect(loft.name).toBe(name);
    expect(loft.geometry.getAttribute("position").count).toBeGreaterThan(0);
    // the lattice comes in a `lattice` message of its own
    expect(lattice).toBe(null);
    // a pod has no station outline
    expect(outlines.geometry.instanceCount > 0).toBe(name !== "pod");
  }
});

test("the loft geometry has the triangles and the points of the message; the outlines are closed", () => {
  const part = scene.parts[0];
  const arrays = parts.get(part.name)!;
  const { loft, outlines } = partObjects(part, arrays, "#77aadd");
  const position = loft.geometry.getAttribute("position");
  expect(position.array).toEqual(arrays.loft_points); // body axes, not changed
  expect(position.itemSize).toBe(3);
  expect(loft.geometry.getIndex()!.array).toEqual(arrays.loft_triangles);
  expect(loft.geometry.getAttribute("normal").count).toBe(position.count);
  // the outlines: each station is a closed outline
  expect(outlines.geometry.instanceCount).toBe(
    arrays.outline_points.length / 3,
  );
  expect(arrays.outline_starts.length - 1).toBeGreaterThan(2);
});

test("the lattice of a part: the four edges of each ring of corners", () => {
  const [made] = madeLattices(scene, (name) => parts.get(name)?.loft_points);
  const arrays = arraysOf(
    made.message as { arrays: { name: string; dtype: string }[] },
    made.frames,
  ) as unknown as LatticeArrays;
  const lattice = latticeObject("wing", arrays, "#77aadd");
  const rings = arrays.lattice_corners.length / 12;
  expect(rings).toBe(2);
  expect(lattice.geometry.instanceCount).toBe(rings * 4);
  expect(lattice.name).toBe("wing:lattice");
  const start = lattice.geometry.getAttribute(
    "instanceStart",
  ) as InterleavedBufferAttribute;
  const end = lattice.geometry.getAttribute(
    "instanceEnd",
  ) as InterleavedBufferAttribute;
  const corner = (ring: number, index: number) =>
    Array.from(
      arrays.lattice_corners.slice(
        (ring * 4 + index) * 3,
        (ring * 4 + index) * 3 + 3,
      ),
    );
  const point = (attribute: InterleavedBufferAttribute, i: number) => [
    attribute.getX(i),
    attribute.getY(i),
    attribute.getZ(i),
  ];
  expect(point(start, 4 + 3)).toEqual(corner(1, 3)); // ring 1, edge 3: corner 3 to corner 0
  expect(point(end, 4 + 3)).toEqual(corner(1, 0));
  // the lattice is drawn nearer than it is: it shows through the skin of its loft
  expect(lattice.material.polygonOffset).toBe(true);
});

test("a reference has one draw group for each group of the file", () => {
  const found = madeReference("hull");
  const message = found.message as ReferenceRead;
  const arrays = arraysOf(message, found.frames) as unknown as ReferenceArrays;
  const one = referenceObjects(message, arrays);
  expect([...one.keys()]).toEqual(["all"]);
  const two: ReferenceRead = {
    ...message,
    groups: [
      { ...message.groups[0], name: "left", first: 0, count: 3 },
      {
        ...message.groups[0],
        name: "right",
        first: 3,
        count: 1,
        visible: false,
      },
    ],
  };
  const meshes = referenceObjects(two, arrays);
  expect([...meshes.keys()]).toEqual(["left", "right"]);
  const [left, right] = meshes.values();
  expect(left.geometry).toBe(right.geometry); // one geometry
  expect(left.geometry.groups).toEqual([
    { start: 0, count: 9, materialIndex: 0 },
    { start: 9, count: 3, materialIndex: 1 },
  ]);
  expect(left.geometry.getAttribute("position").array).toEqual(arrays.points);
  expect(left.geometry.getIndex()!.array).toEqual(arrays.triangles);
  expect(left.visible).toBe(true);
  expect(right.visible).toBe(false); // visible: false in the file
  // each mesh draws its own group only, as a ghost
  const materials = (mesh: typeof left) =>
    mesh.material as {
      visible: boolean;
      opacity: number;
      depthWrite: boolean;
      transparent: boolean;
    }[];
  expect(materials(left).map((m) => m.visible)).toEqual([true, false]);
  expect(materials(right).map((m) => m.visible)).toEqual([false, true]);
  const ghost = materials(left)[0];
  expect([ghost.opacity, ghost.depthWrite, ghost.transparent]).toEqual([
    0.35,
    false,
    true,
  ]);
  expect(left.renderOrder).toBeGreaterThan(0); // after the lofts
});

test("a loft gets its search tree when it is made, and loses it when it is disposed", () => {
  const part = scene.parts[0];
  const objects = partObjects(part, parts.get(part.name)!);
  const geometry = objects.loft.geometry;
  expect(geometry.boundsTree).toBeDefined();
  disposePart(objects);
  expect(geometry.boundsTree ?? null).toBeNull();
});
