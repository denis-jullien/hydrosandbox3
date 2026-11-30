// copied from fcs-webgui at commit 95c7625
// (src/lib/vessel/vortexLines.ts; its styles made general: lattice, outline, axis, hinge,
// selection, casing, mark, mark_casing.)
//
// Wide lines: the line primitive of WebGPU is 1 px wide, so a batch is a LineSegments2 of
// three.js with a Line2NodeMaterial, instanced: one draw for each batch, whatever the number of
// segments. The buffers are written in place and grow (doubled) only when a batch gets more
// segments than they hold. One colour for each batch; a graded batch (the grid, grid.ts) has a
// colour at each end of each segment, and the colour changes along the segment in a straight
// line between the two.

import {
  Box3,
  Color,
  Sphere,
  InstancedInterleavedBuffer,
  InterleavedBufferAttribute,
  Line2NodeMaterial,
  type ColorRepresentation,
} from "three/webgpu";
import {
  attribute,
  clamp,
  diffuseColor,
  mix,
  positionGeometry,
} from "three/tsl";
import { LineSegments2 } from "three/examples/jsm/lines/webgpu/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";

export type LineStyleName =
  | "lattice"
  | "outline"
  | "axis"
  | "hinge"
  | "selection"
  | "casing"
  | "mark"
  | "mark_casing"
  | "grid"
  | "grid_major";

/** The width (CSS pixels) and the opacity of each style of line. */
export const LINE_STYLES: Record<
  LineStyleName,
  { width: number; opacity: number }
> = {
  lattice: { width: 1, opacity: 0.8 },
  outline: { width: 1.5, opacity: 1 },
  axis: { width: 2, opacity: 1 },
  hinge: { width: 3, opacity: 1 },
  selection: { width: 3, opacity: 1 }, // the outline of a selected part
  casing: { width: 5, opacity: 1 }, // the white edge under the outline of a selected part
  mark: { width: 1.5, opacity: 1 }, // a thin line of a mass mark (mass_marks.ts)
  mark_casing: { width: 3, opacity: 1 }, // the light edge under a thin line of a mass mark
  grid: { width: 1, opacity: 1 }, // a line of the grid (grid.ts)
  grid_major: { width: 1.5, opacity: 1 }, // each tenth line of the grid, from the origin
};

/** Line2NodeMaterial whose transparency is plain alpha blending: the transparent path of three.js
 *  blends against a mip-mapped copy of the whole opaque frame (a full-screen copy each frame). */
class BlendedLineMaterial extends Line2NodeMaterial {
  override setupDiffuseColor(builder: unknown): void {
    const transparent = this.transparent;
    this.transparent = false;
    try {
      (
        Line2NodeMaterial.prototype as unknown as {
          setupDiffuseColor(b: unknown): void;
        }
      ).setupDiffuseColor.call(this, builder);
    } finally {
      this.transparent = transparent;
    }
  }
}

/** The material of a graded batch: the colour at a point of a segment is the colour of its
 *  start and of its end, mixed in a straight line along the segment (`instanceColorStart`,
 *  `instanceColorEnd`), times the colour of the material. The `y` of the quad of a segment is
 *  0 at its start and 1 at its end (LineSegmentsGeometry); the varying is perspective
 *  correct, so the mix follows the length in 3-D. The caps (y under 0 or over 1) take the
 *  colour of their end. */
class GradedLineMaterial extends BlendedLineMaterial {
  override setupDiffuseColor(builder: unknown): void {
    super.setupDiffuseColor(builder);
    const along = clamp(positionGeometry.y, 0, 1);
    diffuseColor.rgb.mulAssign(
      mix(
        attribute("instanceColorStart"),
        attribute("instanceColorEnd"),
        along,
      ),
    );
  }
}

/** A batch of line segments of one style and one colour (or, graded, a colour at each end of
 *  each segment: `set` takes them). */
export class LineBatch {
  readonly lines: LineSegments2;
  readonly geometry = new LineSegmentsGeometry();
  readonly material: Line2NodeMaterial;
  private capacity = 0;

  constructor(
    style: LineStyleName,
    colour: ColorRepresentation,
    readonly graded = false,
  ) {
    const s = LINE_STYLES[style];
    const Material = graded ? GradedLineMaterial : BlendedLineMaterial;
    this.material = new Material({
      linewidth: s.width,
      color: new Color(colour),
      transparent: s.opacity < 1,
      opacity: s.opacity,
      depthWrite: s.opacity >= 1,
    });
    this.lines = new LineSegments2(this.geometry, this.material);
    this.lines.name = style;
    this.lines.renderOrder = s.opacity < 1 ? 2 : 1;
    this.allocate(64);
    this.set(new Float32Array(0));
  }

  private allocate(capacity: number): void {
    const positions = new InstancedInterleavedBuffer(
      new Float32Array(capacity * 6),
      6,
      1,
    );
    this.geometry.setAttribute(
      "instanceStart",
      new InterleavedBufferAttribute(positions, 3, 0),
    );
    this.geometry.setAttribute(
      "instanceEnd",
      new InterleavedBufferAttribute(positions, 3, 3),
    );
    if (this.graded) {
      const colours = new InstancedInterleavedBuffer(
        new Float32Array(capacity * 6),
        6,
        1,
      );
      this.geometry.setAttribute(
        "instanceColorStart",
        new InterleavedBufferAttribute(colours, 3, 0),
      );
      this.geometry.setAttribute(
        "instanceColorEnd",
        new InterleavedBufferAttribute(colours, 3, 3),
      );
    }
    this.capacity = capacity;
  }

  /** The segments: six numbers for each (start x, y, z, end x, y, z), in body axes. A graded
   *  batch takes `colours` too: six numbers for each segment (the red, green and blue of its
   *  start and of its end, linear, 0 to 1). */
  set(segments: Float32Array, colours?: Float32Array): void {
    const count = segments.length / 6;
    if (count > this.capacity) {
      let capacity = this.capacity;
      while (capacity < count) capacity *= 2;
      this.allocate(capacity);
    }
    write(this.geometry, "instanceStart", segments);
    if (this.graded) {
      if ((colours?.length ?? 0) !== segments.length)
        throw new Error("a graded batch takes a colour for each end");
      if (colours) write(this.geometry, "instanceColorStart", colours);
    }
    this.geometry.instanceCount = count;
    // the bounds of the segments only: the buffer can hold more (zeros)
    const box = new Box3().setFromArray(segments);
    this.geometry.boundingBox = box;
    this.geometry.boundingSphere = box.getBoundingSphere(new Sphere());
    this.lines.visible = count > 0;
  }

  /** Give the lines the width of `style` and the colour `colour` (a mark that is selected:
   *  mass_marks.ts). The two styles must have the same opacity. True when something changed. */
  restyle(style: LineStyleName, colour: ColorRepresentation): boolean {
    const width = LINE_STYLES[style].width;
    const next = new Color(colour);
    if (this.material.linewidth === width && this.material.color.equals(next))
      return false;
    this.material.linewidth = width;
    this.material.color.copy(next);
    return true;
  }

  dispose(): void {
    this.lines.removeFromParent();
    this.geometry.dispose();
    this.material.dispose();
  }
}

/** Write `values` at the start of the interleaved buffer of the attribute `name`. */
function write(
  geometry: LineSegmentsGeometry,
  name: string,
  values: Float32Array,
): void {
  const found = geometry.getAttribute(name) as InterleavedBufferAttribute;
  const buffer = found.data as InstancedInterleavedBuffer;
  (buffer.array as Float32Array).set(values);
  buffer.addUpdateRange(0, values.length);
  buffer.needsUpdate = true;
}
