// The fine water tile around the boat (Medium / High): 20 m at 8 cm vertex spacing, snapped to its
// vertex grid, with a flange hiding the seam with the coarse tiles (which discard fragments inside
// it); its vertices carry wakeFine = 1 (the strut band displaces them).
import { BufferAttribute, BufferGeometry } from 'three';

export const FINE_SIZE = 20;
export const FINE_SPACING = 0.08;
/** Draw order (Object3D.renderOrder): the fine tile, then the coarse tiles, then the rest of the scene.
 *  The coarse tiles discard inside the fine square, but a WGSL discard still runs the water shader;
 *  drawn after the fine tile, their fragments there fail the depth test first (and so does whatever lies
 *  under the water: the seabed, the foils, the shore below the surface). */
export const FINE_RENDER_ORDER = -2;
export const COARSE_RENDER_ORDER = -1;
/** The flange: the border ring copied FLANGE_W outwards and FLANGE_DROP down, sloping under the coarse
 *  surface. The two surfaces differ by a few mm to cm at the border (the coarse 0.3 m vertices, the
 *  strut band, the furrow); where the coarse stands higher a ray passes over the fine edge and under the
 *  coarse sheet, which a vertical skirt missed: the far edges showed a thin grey square. The flange
 *  catches that ray for camera elevations above atan(DROP / W) ≈ 3°. */
export const FLANGE_W = 1;
export const FLANGE_DROP = 0.05;

export function fineTileGeometry(size: number, spacing: number): BufferGeometry {
    const segs = Math.round(size / spacing), n = segs + 1, half = size / 2;
    const grid = n * n, ring = 4 * segs;
    const pos = new Float32Array((grid + ring) * 3);
    for (let k = 0; k < n; k++) for (let i = 0; i < n; i++) {
        const o = 3 * (k * n + i);
        pos[o] = -half + i * spacing; pos[o + 1] = 0; pos[o + 2] = -half + k * spacing;
    }
    // The border loop (counter-clockwise from (0, 0)), and its flange copy (corners out on both axes).
    const border: number[] = [];
    for (let i = 0; i < segs; i++) border.push(i);                         // k = 0
    for (let k = 0; k < segs; k++) border.push(k * n + segs);              // i = segs
    for (let i = segs; i > 0; i--) border.push(segs * n + i);              // k = segs
    for (let k = segs; k > 0; k--) border.push(k * n);                     // i = 0
    border.forEach((v, j) => {
        const o = 3 * (grid + j);
        const x = pos[3 * v], z = pos[3 * v + 2];
        const out = (c: number) => (Math.abs(c) > half - spacing / 2 ? Math.sign(c) * FLANGE_W : 0);
        pos[o] = x + out(x); pos[o + 1] = -FLANGE_DROP; pos[o + 2] = z + out(z);
    });
    const idx: number[] = [];
    for (let k = 0; k < segs; k++) for (let i = 0; i < segs; i++) {
        const a = k * n + i, b = a + 1, c = a + n, d = c + 1;
        idx.push(a, c, b, b, c, d);
    }
    for (let j = 0; j < ring; j++) {
        const a = border[j], b = border[(j + 1) % ring], a2 = grid + j, b2 = grid + ((j + 1) % ring);
        idx.push(a, b, a2, b, b2, a2);
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    g.setAttribute('wakeFine', new BufferAttribute(new Float32Array(grid + ring).fill(1), 1));
    g.setIndex(idx);
    g.computeVertexNormals();
    return g;
}

export const snapTile = (x: number, spacing: number): number => Math.round(x / spacing) * spacing;

/** The fine tile's centre: the boat a quarter of the tile from its front edge along the bands' smoothed
 *  heading (5 m ahead, 15 m astern at cruise — the 1024² strut box's reach to 12 cm — whatever the strut
 *  band's size: centring on a 2048² box put the boat at the tile's front edge), on the boat at rest or
 *  while no wake runs; snapped to the tile's vertex grid (no shimmer as it moves). */
export function fineTileCentre(boat: { x: number; z: number }, forward: readonly [number, number] | null, spacing: number): [number, number] {
    const [fx, fz] = forward ?? [0, 0], back = FINE_SIZE / 4;
    return [snapTile(boat.x - fx * back, spacing), snapTile(boat.z - fz * back, spacing)];
}

export const wakeHeightFactor = (level: number, exact: boolean): 0 | 1 => (level > 0 && !exact ? 1 : 0);
