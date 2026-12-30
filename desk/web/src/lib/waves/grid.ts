// The sea on a grid around the vessel, made once a frame: a pixel or a vertex of the water reads it in place
// of a sum of all components (450 for each pixel and vertex were three quarters of the water's GPU time).
// The node values are the coefficients of a uniform cubic B-spline. The spline of the nodes of a wave of
// wave number k is that wave × sinc⁴(kΔ/2π) for each axis, so each amplitude is divided by it: the wave at
// its full height, its slope the exact derivative of the spline. What remains is the spline's images, at
// the shortest wave of the grid (CELLS_PER_WAVE) 1.7 % of its height and 5 % of its slope, less by the
// fourth power for a longer one. A shorter wave is not on the grid: the shaders sum it.
import type { SeaData } from './sea';

/** Nodes for each side: the smallest that holds the shortest wave of the sea. */
const SIDES = [256, 512, 1024] as const;
export const MAX_SIDE = 1024;
/** Cells in the shortest wave of the grid (a choice: the images above). */
export const CELLS_PER_WAVE = 3.7;
/** Fewer components than this are summed directly (a choice: a grid read is 16 loads). */
export const MIN_GRID_COMPONENTS = 16;
/** Nodes past the reach on each side: the four of a spline cell, and the snap of the centre. */
const MARGIN = 4;

export interface GridSpec { side: number; cell: number }

/** The grid that reaches `radius` (m) for waves of `shortest` (m); the finest one if none holds it. */
export function gridFor(shortest: number, radius: number): GridSpec {
    const specs = SIDES.map((side) => ({ side, cell: (2 * radius) / (side - 2 * MARGIN) }));
    return specs.find((s) => shortest >= CELLS_PER_WAVE * s.cell) ?? specs[specs.length - 1];
}

/** The components of both seas that the grid holds (`on`) and the grid; null: all summed directly. */
export function planGrid(sea: SeaData, radius: number): { spec: GridSpec; kMax: number } | null {
    const k = [...sea.before.k, ...sea.after.k];
    if (k.length < MIN_GRID_COMPONENTS) return null;
    const spec = gridFor((2 * Math.PI) / k.reduce((a, b) => Math.max(a, b), 0), radius);
    return { spec, kMax: (2 * Math.PI) / (CELLS_PER_WAVE * spec.cell) };
}

/** sinc⁴(kΔ/2π): what the spline leaves of a wave along one axis. */
export function splineShare(kCell: number): number {
    const x = kCell / 2;
    return Math.abs(x) < 1e-6 ? 1 : (Math.sin(x) / x) ** 4;
}
