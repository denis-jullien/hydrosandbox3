import type { FlowLattice, ViewFlowMsg } from '../vortices';

/** Two parts at y 0 and y 10: `a` with two strips of two rings, `b` with one strip of one ring; each ring
 *  1 m square, the leading edge at x 0, the flow to minus x. */
export const flowLattice: FlowLattice = { ring_strip: [0, 0, 1, 1, 2], ring_part: [0, 0, 0, 0, 1], part_names: ['a', 'b'] };
const RINGS: [number, number][] = [[0, 0], [-1, 0], [0, 1], [-1, 1], [0, 10]];   // front x, first y
const AFT = [[-2, 0], [-2, 1], [-2, 2], [-1, 10], [-1, 11]];                     // the nodes of row 0 of the wake

/** `gamma`: of the five rings; `wake`: a row of three for each row, the newest first. */
export function flowMessage(gamma: number[], wake: number[][]): ViewFlowMsg {
    return {
        stamp: { sec: 0, nanosec: 0 }, epoch: 0,
        ring_gamma: gamma,
        ring_corners: RINGS.flatMap(([x, y]) => [x, y, 0, x, y + 1, 0, x - 1, y + 1, 0, x - 1, y, 0]),
        wake_gamma: wake.flat(),
        wake_nodes: wake.length ? Array.from({ length: wake.length + 1 }, (_, k) => AFT.flatMap(([x, y]) => [x - k, y, 0])).flat() : [],
    };
}
