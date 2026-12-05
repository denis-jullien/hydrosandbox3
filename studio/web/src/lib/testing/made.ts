// Messages of protocol 5 that the records do not have yet, made for the unit tests: a read
// reference, a lattice of a part and the `solve` message with its checks. The second part of a
// picture (the mesh, the references, the checks) comes from jobs that the server does not run
// yet; when it does, the records hold these messages and the tests read them there.
import type {
  ArrayEntry,
  Check,
  ReferenceGroup,
  SceneMessage,
  SolveMessage,
} from "#lib/link/protocol.ts";
import {
  recorded,
  recordedOf,
  type Recorded,
  type RecordName,
} from "./record.ts";

/** The frames and the `arrays` field of typed arrays, in their order. */
function framed(arrays: Record<string, Float32Array | Uint32Array>): {
  entries: ArrayEntry[];
  frames: ArrayBuffer[];
} {
  const entries: ArrayEntry[] = [];
  const frames: ArrayBuffer[] = [];
  for (const [name, values] of Object.entries(arrays)) {
    const width = name === "points" ? 3 : name === "triangles" ? 3 : 1;
    const shape =
      name === "lattice_corners"
        ? [values.length / 12, 4, 3]
        : width === 1
          ? [values.length]
          : [values.length / width, width];
    entries.push({
      name,
      dtype: values instanceof Float32Array ? "f4" : "u4",
      shape,
    });
    frames.push(values.slice().buffer);
  }
  return { entries, frames };
}

/** A reference `name` that was read: 6 points and 4 triangles, a flat plate of 1.6 m by
 *  0.6 m at z = -0.4 m (body axes), in the groups `groups` (default: one group `all` with the
 *  4 triangles). */
export function madeReference(
  name = "hull",
  groups?: Partial<ReferenceGroup>[],
): Recorded {
  const points = new Float32Array([
    -0.8, -0.3, -0.4, 0, -0.3, -0.4, 0.8, -0.3, -0.4, -0.8, 0.3, -0.4, 0, 0.3,
    -0.4, 0.8, 0.3, -0.4,
  ]);
  const triangles = new Uint32Array([0, 1, 4, 0, 4, 3, 1, 2, 5, 1, 5, 4]);
  const { entries, frames } = framed({ points, triangles });
  const made = (groups ?? [{ name: "all", first: 0, count: 4 }]).map(
    (g, k): ReferenceGroup => ({
      name: `g${k}`,
      layer: [],
      colour: null,
      visible: true,
      first: 0,
      count: 0,
      ...g,
    }),
  );
  return {
    message: {
      type: "reference",
      name,
      file: `${name}.stl`,
      digest: `made-${name}`,
      deflection_m: null,
      notes: [],
      groups: made,
      arrays: entries,
      t_s: 0,
    },
    frames,
  };
}

/** A lattice for each part of `scene` that is not a pod: two rings of four corners, the
 *  first eight points of its loft (so the lattice is inside the box of the loft). `loft`
 *  gives the loft points of a part. */
export function madeLattices(
  scene: SceneMessage,
  loft: (part: string) => Float32Array | undefined,
): Recorded[] {
  return scene.parts.flatMap((part): Recorded[] => {
    const points = loft(part.name);
    if (part.kind === "pod" || points === undefined || points.length < 24)
      return [];
    const { entries, frames } = framed({
      lattice_corners: points.slice(0, 24),
    });
    return [
      {
        message: {
          type: "lattice",
          name: part.name,
          digest: `made-${part.name}`,
          arrays: entries,
          t_s: 0,
        },
        frames,
      },
    ];
  });
}

/** The `solve` message of the picture `picture` with the checks `checks` (the mesh is
 *  current). */
export function madeSolve(checks: Check[], picture = 1): SolveMessage {
  return {
    type: "solve",
    picture,
    display: false,
    mesh: { state: "current", changed: [], message: null },
    checks,
    warnings: [],
    tables: { state: "none", missing: [] },
    t_s: 0,
  };
}

/** The made lattices (`madeLattices`) of the parts of the record `name`. */
export function madeLatticesOf(name: RecordName): Recorded[] {
  const record = recorded(name);
  const loft = (part: string) => {
    const found = record.find(
      ({ message }) => message.type === "part" && message.name === part,
    );
    return found === undefined ? undefined : new Float32Array(found.frames[0]);
  };
  return madeLattices(recordedOf(name, "scene"), loft);
}
