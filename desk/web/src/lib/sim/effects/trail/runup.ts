// The run-up hump at each strut's leading edge (Chapman: the sheet climbs about half a chord): packed
// relative to the fine tile's centre (f64 differences, one f32 rounding) for the water's vertex stage.
import { runupHeight } from './sources';

export interface RunupSource { point: { x: number; z: number }; chordDir: { x: number; z: number }; chord: number; flowSpeed: number }

export function packRunup(struts: readonly RunupSource[], tileX: number, tileZ: number, out: Float32Array): number {
    const n = Math.min(struts.length, 8);
    for (let j = 0; j < n; j++) {
        const s = struts[j], o = 4 * j, h = s.chord / 2;
        out[o] = Math.fround(s.point.x - s.chordDir.x * h - tileX);
        out[o + 1] = Math.fround(s.point.z - s.chordDir.z * h - tileZ);
        out[o + 2] = runupHeight(s.flowSpeed, s.chord);
        out[o + 3] = h;
    }
    return n;
}
