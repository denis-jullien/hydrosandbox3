// The marks of the scene: for each frame its pivot as a point and, for a revolute joint, its axis
// as a line of 0.1 m through the pivot; for each part with flaps the hinge line of each flap, from
// the scene of the craft (sets.ts, `craftScene`); and for each flap its hinge line in the colour
// of the selection, which shows when the flap is marked (a selected flap, or the actuator that
// drives it). The frames and the hinge lines are in body axes;
// the hinge lines are in a group of their own that the page puts in the group of the arrays. The
// marks are drawn over the lofts and the ghost (no depth test, drawn last): a pivot and a hinge are
// inside a part.
//
// The pivot is a cross of three lines along x, y and z. The cross has the same size on the
// screen at each distance: `scalePivots` sets its scale from the view before each frame, so
// that each arm is PIVOT_PX CSS pixels long (both cameras). The width of each line is in
// pixels too (lines.ts). The axis line keeps its length of 0.1 m: it is a length of the craft.
import { Group, type ColorRepresentation } from "three/webgpu";
import type { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import type { SceneFrame, ScenePart } from "#lib/link/protocol.ts";
import { metresPerPixel, type Size, type ViewState } from "./camera.ts";
import { LineBatch, type LineStyleName } from "./lines.ts";
import type { CraftScene } from "./sets.ts";

/** The length of the line of a joint axis, metres. */
export const AXIS_LENGTH_M = 0.1;
/** The length of each arm of the cross of a pivot on the screen, CSS pixels. */
export const PIVOT_PX = 14;
/** The draw order of the marks: after the lofts, the lines and the ghost. */
export const MARK_ORDER = 5;
/** A cross of three lines of half length 1 along x, y and z, about the origin. */
const UNIT_CROSS = new Float32Array([
  -1, 0, 0, 1, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, -1, 0, 0, 1,
]);

/** The axis of a joint (the kind `joint` of the scene: a revolute joint), centred on the pivot,
 *  in the axes of the scene; none for another frame (a mount, the body). */
export function axisSegments(frame: SceneFrame): Float32Array {
  if (frame.kind !== "joint" || !frame.axis) return new Float32Array(0);
  const [x, y, z] = frame.pivot;
  const [hx, hy, hz] = frame.axis.map((v) => (v * AXIS_LENGTH_M) / 2);
  return new Float32Array([x - hx, y - hy, z - hz, x + hx, y + hy, z + hz]);
}

/** The segments of the hinge lines of the flaps of a part: hinge_a to hinge_b for each. */
export function hingeSegments(part: ScenePart): Float32Array {
  return new Float32Array(
    part.flaps.flatMap((flap) => [...flap.hinge_a, ...flap.hinge_b]),
  );
}

/** A batch of lines of a mark: drawn over the lofts and the ghost (no depth test, drawn last,
 *  at the draw order `order`). */
export function markLines(
  style: LineStyleName,
  colour: ColorRepresentation,
  order = MARK_ORDER,
): LineBatch {
  const batch = new LineBatch(style, colour);
  batch.material.depthTest = false;
  // in the transparent list (opacity stays 1): three.js draws the opaque list first, and the
  // render order sorts only inside a list; so the marks come after the ghost, not under it
  batch.material.transparent = true;
  batch.lines.renderOrder = order;
  return batch;
}

type FrameMark = { group: Group; cross: LineBatch; axis: LineBatch | null };

export class SceneMarks {
  /** The marks of the frames, in the axes of the scene. The page adds the group to the root of
   *  the stage. */
  readonly group = new Group();
  /** The hinge lines, in body axes (the records of the parts of the craft): the page puts the
   *  group in the group of the arrays (drawing.ts). */
  readonly hingeGroup = new Group();
  private readonly frameMarks = new Map<string, FrameMark>();
  private readonly hingeLines = new Map<string, LineBatch>();
  private readonly flapLines = new Map<string, LineBatch>();
  private scene: CraftScene | null = null;
  private readonly frameColour: ColorRepresentation;
  private readonly hingeColour: ColorRepresentation;
  private readonly chosenColour: ColorRepresentation;

  /** `chosenColour`: the hinge line of a marked flap (the selection colour of theme.css,
   *  `--selection-colour`). */
  constructor(
    frameColour: ColorRepresentation = "#10151c",
    hingeColour: ColorRepresentation = "#cc3311",
    chosenColour: ColorRepresentation = "#1c58c7",
  ) {
    this.group.name = "marks";
    this.hingeGroup.name = "hinge lines";
    this.frameColour = frameColour;
    this.hingeColour = hingeColour;
    this.chosenColour = chosenColour;
  }

  /** The mark of each frame (its cross and its axis), by its name. */
  get frames(): ReadonlyMap<string, Group> {
    return new Map([...this.frameMarks].map(([k, v]) => [k, v.group]));
  }

  /** The hinge lines of each part with flaps, by the name of the part. */
  get hinges(): ReadonlyMap<string, LineSegments2> {
    return new Map([...this.hingeLines].map(([k, v]) => [k, v.lines]));
  }

  /** The hinge line of each flap in the colour of the selection, by the name of the flap. */
  get flaps(): ReadonlyMap<string, LineSegments2> {
    return new Map([...this.flapLines].map(([k, v]) => [k, v.lines]));
  }

  /** The cross of the pivot of the frame `name`, or undefined. */
  pivot(name: string): LineSegments2 | undefined {
    return this.frameMarks.get(name)?.cross.lines;
  }

  /** Make the marks of `scene` (null: none). True when the marks changed. */
  sync(scene: CraftScene | null): boolean {
    if (scene === this.scene) return false;
    this.clear();
    this.scene = scene;
    for (const frame of scene?.frames ?? []) {
      const group = new Group();
      group.name = `frame:${frame.name}`;
      const cross = this.batch("hinge", this.frameColour, group); // 3 px lines
      cross.set(UNIT_CROSS);
      cross.lines.position.set(...frame.pivot);
      const segments = axisSegments(frame);
      let axis: LineBatch | null = null;
      if (segments.length > 0) {
        axis = this.batch("axis", this.frameColour, group);
        axis.set(segments);
      }
      this.group.add(group);
      this.frameMarks.set(frame.name, { group, cross, axis });
    }
    for (const part of scene?.parts ?? []) {
      if (part.flaps.length === 0) continue;
      const batch = this.batch("hinge", this.hingeColour, this.hingeGroup);
      batch.set(hingeSegments(part));
      batch.lines.name = `${part.name}:hinges`;
      this.hingeLines.set(part.name, batch);
      for (const flap of part.flaps) {
        const chosen = this.batch("hinge", this.chosenColour, this.hingeGroup);
        chosen.set(new Float32Array([...flap.hinge_a, ...flap.hinge_b]));
        chosen.lines.name = `${flap.name}:hinge`;
        this.flapLines.set(flap.name, chosen);
      }
    }
    return true;
  }

  /** Scale each cross so that its arms are PIVOT_PX pixels long in `view` on a window of
   *  `window` CSS pixels. A pivot is in body axes; the view point is (x, -y, -z). */
  scalePivots(view: ViewState, window: Size): void {
    for (const { cross } of this.frameMarks.values()) {
      const p = cross.lines.position;
      const metres = metresPerPixel([p.x, -p.y, -p.z], view, window);
      cross.lines.scale.setScalar(Math.max(metres * PIVOT_PX, 1e-6));
      cross.lines.updateMatrix();
    }
  }

  dispose(): void {
    this.clear();
    this.scene = null;
  }

  private batch(
    style: "axis" | "hinge",
    colour: ColorRepresentation,
    parent: Group,
  ): LineBatch {
    const batch = markLines(style, colour);
    parent.add(batch.lines);
    return batch;
  }

  private clear(): void {
    for (const { group, cross, axis } of this.frameMarks.values()) {
      cross.dispose();
      axis?.dispose();
      group.removeFromParent();
    }
    for (const batch of this.hingeLines.values()) batch.dispose();
    for (const batch of this.flapLines.values()) batch.dispose();
    this.frameMarks.clear();
    this.hingeLines.clear();
    this.flapLines.clear();
  }
}
