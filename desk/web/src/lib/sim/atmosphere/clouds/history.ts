// The clouds' temporal history: two targets alternate (no copies). Each frame the resolve reads the one it
// wrote the frame before (`prev`) and writes the other; the composite and the aerial perspective then read
// the one just written (`latest`). The texture nodes are re-pointed, their samples follow (three's
// TextureNode clones read their base's value).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { HalfFloatType, RenderTarget } from 'three/webgpu';
import { texture } from 'three/tsl';

/** The resolve's outputs: the clouds' colour, and the aux (shadow length, front depth). */
export interface HistoryNodes { color: any; aux: any }

const target = () => new RenderTarget(1, 1, { count: 2, type: HalfFloatType, depthBuffer: false });
const nodes = (t: RenderTarget): HistoryNodes => ({ color: texture(t.textures[0]), aux: texture(t.textures[1]) });
const point = (n: HistoryNodes, t: RenderTarget): void => {
    n.color.value = t.textures[0];
    n.aux.value = t.textures[1];
};

export class ResolveHistory {
    readonly targets: [RenderTarget, RenderTarget] = [target(), target()];
    /** What the resolve reads: last frame's output. */
    readonly prev: HistoryNodes = nodes(this.targets[1]);
    /** What the composite and the aerial perspective read: this frame's output. */
    readonly latest: HistoryNodes = nodes(this.targets[0]);
    private written = 0;

    /** The target this frame's resolve writes; its history (`prev`) is the other one. */
    begin(): RenderTarget {
        point(this.prev, this.targets[this.written]);
        return this.targets[1 - this.written];
    }

    /** After the resolve: `latest` is what it wrote. */
    end(): void {
        this.written = 1 - this.written;
        point(this.latest, this.targets[this.written]);
    }

    setSize(w: number, h: number): void {
        for (const t of this.targets) t.setSize(w, h);
    }

    dispose(): void {
        for (const t of this.targets) t.dispose();
    }
}
