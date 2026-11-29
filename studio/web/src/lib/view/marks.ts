// The marks of the scene: for each frame its pivot as a point (a small cross of three lines, so
// that it has the same width on the screen at each distance) and, for a revolute joint, its
// axis as a line of 0.1 m through the pivot; for each part with flaps the hinge line of each
// flap. All in body axes, from the `scene` message. The marks are drawn over the lofts (no
// depth test): a pivot and a hinge are inside a part.
import { Group, type ColorRepresentation } from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import type {
  SceneFrame,
  SceneMessage,
  ScenePart,
} from "#lib/link/protocol.ts";
import { LineBatch } from "./lines.ts";

/** The length of the line of a joint axis, metres. */
export const AXIS_LENGTH_M = 0.1;
/** The half length of each line of the cross of a pivot, metres. */
export const PIVOT_HALF_M = 0.015;
/** The draw order of the marks: after the lofts, the lines and the ghost. */
const MARK_ORDER = 5;

/** The segments of a frame: the cross at its pivot (along x, y, z), then the axis of a
 *  revolute joint, centred on the pivot. */
export function frameSegments(frame: SceneFrame): Float32Array {
  const [x, y, z] = frame.pivot;
  const h = PIVOT_HALF_M;
  const values = [
    [x - h, y, z, x + h, y, z],
    [x, y - h, z, x, y + h, z],
    [x, y, z - h, x, y, z + h],
  ];
  if (frame.kind === "revolute" && frame.axis) {
    const half = frame.axis.map((v) => (v * AXIS_LENGTH_M) / 2);
    values.push([
      x - half[0],
      y - half[1],
      z - half[2],
      x + half[0],
      y + half[1],
      z + half[2],
    ]);
  }
  return new Float32Array(values.flat());
}

/** The segments of the hinge lines of the flaps of a part: hinge_a to hinge_b for each. */
export function hingeSegments(part: ScenePart): Float32Array {
  return new Float32Array(
    part.flaps.flatMap((flap) => [...flap.hinge_a, ...flap.hinge_b]),
  );
}

export class SceneMarks {
  /** The marks, in body axes. The page adds the group to the root of the stage. */
  readonly group = new Group();
  private readonly frameLines = new Map<string, LineBatch>();
  private readonly hingeLines = new Map<string, LineBatch>();
  private scene: SceneMessage | null = null;
  private readonly frameColour: ColorRepresentation;
  private readonly hingeColour: ColorRepresentation;

  constructor(
    frameColour: ColorRepresentation = "#ffffff",
    hingeColour: ColorRepresentation = "#ee3377",
  ) {
    this.group.name = "marks";
    this.frameColour = frameColour;
    this.hingeColour = hingeColour;
  }

  /** The lines of each frame, by its name. */
  get frames(): ReadonlyMap<string, LineSegments2> {
    return new Map([...this.frameLines].map(([k, v]) => [k, v.lines]));
  }

  /** The hinge lines of each part with flaps, by the name of the part. */
  get hinges(): ReadonlyMap<string, LineSegments2> {
    return new Map([...this.hingeLines].map(([k, v]) => [k, v.lines]));
  }

  /** Make the marks of `scene` (null: none). True when the marks changed. */
  sync(scene: SceneMessage | null): boolean {
    if (scene === this.scene) return false;
    this.clear();
    this.scene = scene;
    for (const frame of scene?.frames ?? []) {
      const batch = this.batch("axis", this.frameColour);
      batch.set(frameSegments(frame));
      batch.lines.name = `frame:${frame.name}`;
      this.frameLines.set(frame.name, batch);
    }
    for (const part of scene?.parts ?? []) {
      if (part.flaps.length === 0) continue;
      const batch = this.batch("hinge", this.hingeColour);
      batch.set(hingeSegments(part));
      batch.lines.name = `${part.name}:hinges`;
      this.hingeLines.set(part.name, batch);
    }
    return true;
  }

  dispose(): void {
    this.clear();
    this.scene = null;
  }

  private batch(style: "axis" | "hinge", colour: ColorRepresentation) {
    const batch = new LineBatch(style, colour);
    batch.material.depthTest = false;
    batch.lines.renderOrder = MARK_ORDER;
    this.group.add(batch.lines);
    return batch;
  }

  private clear(): void {
    for (const batch of this.frameLines.values()) batch.dispose();
    for (const batch of this.hingeLines.values()) batch.dispose();
    this.frameLines.clear();
    this.hingeLines.clear();
  }
}
