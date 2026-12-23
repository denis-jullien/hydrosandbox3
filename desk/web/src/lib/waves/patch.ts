// The sea near the vessel for the many reads of one frame (the hull's contact test, the waterline of
// each emitter, the depth of each strip): `waterHeight` sums all components (hundreds) for each read.
// The patch sums them once for each node of a grid that is needed, and reads between the nodes with a
// cubic (Catmull-Rom) in each direction. Off the grid it gives `waterHeight` itself.
import type { SeaData } from './sea';
import { waterHeight } from './surface';

/** The grid: 0.125 m between nodes. The shortest wave of a sea with Tp 3 s is 0.88 m (band to 4 ω_p,
 *  src/hydrosandbox/sea/systems.py): 7 nodes. patch.test.ts gives the error. */
export const PATCH_STEP = 0.125;
const N = 192;                                       // 24 m: the longest vessel (POC, 7 m) and its waterlines
const HALF = (N * PATCH_STEP) / 2;

const cubic = (a: number, b: number, c: number, d: number, t: number): number =>
    b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)));

export class SeaPatch {
    private readonly eta = new Float64Array(N * N);
    private readonly made = new Uint32Array(N * N);
    private frame = 0;
    private sea: SeaData | null = null;
    private t = 0;
    private cx = 0;
    private cz = 0;

    /** Start a frame: the sea at sim time t, with the vessel at (cx, cz) in three.js world. */
    begin(sea: SeaData, t: number, cx: number, cz: number): void {
        this.sea = sea;
        this.t = t;
        this.cx = cx;
        this.cz = cz;
        this.frame++;
    }

    private node(i: number, k: number): number {
        const at = k * N + i;
        if (this.made[at] !== this.frame) {
            this.made[at] = this.frame;
            this.eta[at] = waterHeight(this.sea!, this.cx - HALF + i * PATCH_STEP, this.cz - HALF + k * PATCH_STEP, this.t, this.cx, this.cz);
        }
        return this.eta[at];
    }

    /** `waterHeight` of the frame at three.js world (x, z). */
    readonly height = (x: number, z: number): number => {
        if (!this.sea) return 0;
        const u = (x - this.cx + HALF) / PATCH_STEP, v = (z - this.cz + HALF) / PATCH_STEP;
        const i = Math.floor(u), k = Math.floor(v);
        if (!(i >= 1 && k >= 1 && i < N - 2 && k < N - 2)) return waterHeight(this.sea, x, z, this.t, this.cx, this.cz);
        const row = (r: number) => cubic(this.node(i - 1, r), this.node(i, r), this.node(i + 1, r), this.node(i + 2, r), u - i);
        return cubic(row(k - 1), row(k), row(k + 1), row(k + 2), v - k);
    };
}
