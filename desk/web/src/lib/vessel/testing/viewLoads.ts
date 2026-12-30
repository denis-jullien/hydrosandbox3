// A lattice and a loads message for tests: parts of two strips of 0.5 m, each part 1 m aft of the one
// before, each on its own frame.
import type { ViewLoadsMsg } from '../viewLoads';

export function loadsLattice(names: string[]) {
    const strips = names.flatMap((_, p) => [0, 1].map((i) => ({ x: -p || 0, y: i / 2 })));
    return {
        part_names: names, part_frames: names.map((n) => `${n}_frame`), ring_corners: [],
        ring_strip: strips.map((_, s) => s), ring_part: strips.map((_, s) => s >> 1),
        strip_points: strips.flatMap(({ x, y }) => [x, y + 0.25, 1]),
        strip_ends: strips.flatMap(({ x, y }) => [x, y, 1, x, y + 0.5, 1]),
    };
}

const REST = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0];

/** `force(strip)`: the force of each strip; each moment is [1, 2, 3]. */
export function loadsMessage(parts: number, { force = () => [0, 0, 0], cl = [], pose = REST, time = 1, epoch = 1 }: {
    force?: (strip: number) => number[]; cl?: number[]; pose?: number[]; time?: number; epoch?: number;
}): ViewLoadsMsg {
    const forces = Array.from({ length: 2 * parts }, (_, s) => force(s));
    return {
        stamp: { sec: Math.floor(time), nanosec: Math.round((time % 1) * 1e9) }, epoch,
        strip_force_n: forces.flat(),
        part_pose: Array.from({ length: parts }, () => pose).flat(),
        part_wrench: Array.from({ length: parts }, (_, p) => [...forces[2 * p].map((v, i) => v + forces[2 * p + 1][i]), 1, 2, 3]).flat(),
        strip_wrench: forces.flatMap((f) => [...f, 1, 2, 3]),
        strip_cl: cl,
        hull_lift_n: [], hull_point_m: [], hull_width_m: [],
    };
}
