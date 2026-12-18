// The vortex layer's GPU side: one fat-line batch per kind (WebGPU draws plain lines 1 px wide — three's
// LineSegments2 with Line2NodeMaterial, instanced: one draw per kind whatever the segment count), its
// buffers written in place and grown (doubled) only when a frame has more segments than they hold.
// Styles: bound 3 px and joints 2 px solid; trailing legs and buffer segments 1 px, semi-transparent so
// the sheet reads as a surface. Colours per segment (vortices.ts), dimmed by the exposure: unlit
// colours under the takram sky's exposure (≈ 3–12×) washed out to white.

import { Group, InstancedInterleavedBuffer, InterleavedBufferAttribute } from 'three';
import { Line2NodeMaterial } from 'three/webgpu';
import { LineSegments2 } from 'three/examples/jsm/lines/webgpu/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js';
import { VORTEX_KINDS, fillColours, type KindSegments } from './vortices';

const STYLE: { width: number; opacity: number }[] = [
    { width: 3, opacity: 1 },        // bound
    { width: 2, opacity: 1 },        // joint
    { width: 1, opacity: 0.45 },     // trailing leg (frozen)
    { width: 1, opacity: 0.45 },     // buffer trailing
    { width: 1, opacity: 0.45 },     // buffer shed
];

/** Line2NodeMaterial whose transparency is plain alpha blending: three's own transparent path blends
 *  against a mip-mapped copy of the whole opaque frame (a full-screen copy every frame). */
class BlendedLineMaterial extends Line2NodeMaterial {
    override setupDiffuseColor(builder: unknown): void {
        const transparent = this.transparent;
        this.transparent = false;
        try {
            (Line2NodeMaterial.prototype as unknown as { setupDiffuseColor(b: unknown): void }).setupDiffuseColor.call(this, builder);
        } finally {
            this.transparent = transparent;
        }
    }
}

interface Batch { lines: LineSegments2; geometry: LineSegmentsGeometry; material: Line2NodeMaterial; capacity: number }

export class VortexLines {
    readonly group = new Group();
    private readonly batches: Batch[];

    constructor() {
        this.group.name = 'VortexLayer';
        this.batches = STYLE.map((s, kind) => {
            const material = new BlendedLineMaterial({ linewidth: s.width, vertexColors: true, transparent: s.opacity < 1, opacity: s.opacity, depthWrite: s.opacity >= 1 });
            const geometry = new LineSegmentsGeometry();
            const lines = new LineSegments2(geometry, material);
            lines.name = `vortices:${kind}`;
            lines.frustumCulled = false;            // its bounds change every frame
            lines.renderOrder = s.opacity < 1 ? 2 : 1;
            this.group.add(lines);
            const batch = { lines, geometry, material, capacity: 0 };
            this.allocate(batch, 64);
            return batch;
        });
    }

    private allocate(b: Batch, capacity: number): void {
        const positions = new InstancedInterleavedBuffer(new Float32Array(capacity * 6), 6, 1);
        const colours = new InstancedInterleavedBuffer(new Float32Array(capacity * 6), 6, 1);
        b.geometry.setAttribute('instanceStart', new InterleavedBufferAttribute(positions, 3, 0));
        b.geometry.setAttribute('instanceEnd', new InterleavedBufferAttribute(positions, 3, 3));
        b.geometry.setAttribute('instanceColorStart', new InterleavedBufferAttribute(colours, 3, 0));
        b.geometry.setAttribute('instanceColorEnd', new InterleavedBufferAttribute(colours, 3, 3));
        b.capacity = capacity;
    }

    /** One frame: each kind's segments (vortices.segmentsByKind) coloured over ±range. */
    update(kinds: readonly KindSegments[], range: number): void {
        for (let kind = 0; kind < VORTEX_KINDS; kind++) {
            const b = this.batches[kind], k = kinds[kind];
            if (k.count > b.capacity) {
                let capacity = b.capacity;
                while (capacity < k.count) capacity *= 2;
                this.allocate(b, capacity);
            }
            const positions = (b.geometry.attributes.instanceStart as InterleavedBufferAttribute).data as InstancedInterleavedBuffer;
            const colours = (b.geometry.attributes.instanceColorStart as InterleavedBufferAttribute).data as InstancedInterleavedBuffer;
            (positions.array as Float32Array).set(k.positions.subarray(0, k.count * 6));
            fillColours(k.gamma, k.count, range, colours.array as Float32Array);
            positions.addUpdateRange(0, k.count * 6);
            colours.addUpdateRange(0, k.count * 6);
            positions.needsUpdate = true;
            colours.needsUpdate = true;
            b.geometry.instanceCount = k.count;
            b.lines.visible = k.count > 0;
        }
    }

    /** The renderer's tone-mapping exposure this frame: the colours divided by it. */
    setExposure(exposure: number): void {
        const k = exposure > 0 ? 1 / exposure : 1;
        for (const b of this.batches) b.material.color.setScalar(k);
    }

    count(kind: number): number { return this.batches[kind].geometry.instanceCount; }
    geometry(kind: number): LineSegmentsGeometry { return this.batches[kind].geometry; }
    material(kind: number): Line2NodeMaterial { return this.batches[kind].material; }

    dispose(): void {
        this.group.removeFromParent();
        for (const b of this.batches) { b.geometry.dispose(); b.material.dispose(); }
    }
}
