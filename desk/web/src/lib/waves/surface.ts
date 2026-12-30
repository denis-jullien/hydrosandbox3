// The sea of the plant shared by the water, the spray and the wake field: sea.ts's sum of all
// components, at full height near the vessel and faded out far from it, as a TSL function that reads the
// sea's grid (grid.ts, made by seaGridKernel once a frame), plus its CPU twin waterHeight(). NED {n}: X_n north, Y_n east; three.js → NED: X_n = −z, Y_n = +x.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector2, Vector4 } from 'three';
import { Fn, If, Loop, Return, attributeArray, clamp, cos, float, floor, instanceIndex, int, length, max, normalize, sin, uint, uniform, uniformArray, vec2, vec3, vec4 } from 'three/tsl';
import { MAX_SIDE, planGrid, splineShare } from './grid';
import { SEA_ROWS, elevation, fadeWeight, heightBound, type SeaData } from './sea';

/** The sea has its full height to WAVE_FULL_RADIUS (m) from the vessel, then goes linearly to zero at
 *  WAVE_FADE_RADIUS (Godot's vertex_distance_clamped has 85 m). No source for the 45 m. */
export const WAVE_FULL_RADIUS = 45;
export const WAVE_FADE_RADIUS = 85;

// Two uniform arrays of SEA_ROWS vec4: the components on the grid (gridSlots), and the others, which each
// reader sums (directSlots: amplitude × its weight in the fade, k cos χ, k sin χ, the phase ψ at the vessel
// now). The phases are made here each frame in float64, so a float32 sum keeps its precision hours into a
// run and far from the origin. In a fade the sea before, then the sea after; else the sea in use.
const SLOTS = SEA_ROWS;

const distanceFade = (d: number): number =>
    Math.min(1, Math.max(0, (WAVE_FADE_RADIUS - d) / (WAVE_FADE_RADIUS - WAVE_FULL_RADIUS)));

/** η at three.js world (x, z), time t, with the water's fade around the vessel at (cx, cz). */
export function waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number {
    const fade = distanceFade(Math.hypot(x - cx, z - cz));
    return fade === 0 ? 0 : elevation(sea, -z, x, t) * fade;
}

const directSlots = Array.from({ length: SLOTS }, () => new Vector4());
const directNodes: any = uniformArray(directSlots, 'vec4');
/** (amplitude / the spline's share, k along three's +x, k along three's +z, the phase at node (0, 0)). */
export const gridSlots = Array.from({ length: SLOTS }, () => new Vector4());
const gridNodes: any = uniformArray(gridSlots, 'vec4');
/** The nodes; after them (DIRECT_AT) the slots of directNodes for a reader that has no uniform array: the
 *  spray writes them there itself, its landing kernel binds as many storage buffers as it may. */
export const DIRECT_AT = MAX_SIDE * MAX_SIDE;
export const gridHeights: any = attributeArray(DIRECT_AT + 4 * SLOTS, 'float');
/** directNodes as floats: [0, 4 × direct). */
export const directTexel = new Float32Array(4 * SLOTS);

export const waveUniforms = {
    /** The vessel's world x/z of writeSea: the fade centre and the origin of the phases. */
    center: uniform(new Vector2()),
    fadeRadius: uniform(WAVE_FADE_RADIUS),
    // Live slots (together ≤ SLOTS): those that a reader sums, those on the grid. A calm sea has none.
    direct: uniform(0, 'int'),
    grid: uniform(0, 'int'),
    side: uniform(256, 'uint'),
    cell: uniform(1),
    /** Node (0, 0) from the vessel (three's x, z). */
    first: uniform(new Vector2()),
};

/** The height bound of the sea in the slots (`heightBound`, m), for the spray. */
export const seaBound = { value: 0 };

/** The sea at sim time t with the vessel at three.js world (cx, cz), for the shaders of this frame. */
export function writeSea(sea: SeaData, t: number, cx: number, cz: number): void {
    waveUniforms.center.value.set(cx, cz);
    const weight = fadeWeight(sea, t);
    const plan = planGrid(sea, WAVE_FADE_RADIUS);
    let firstX = 0, firstZ = 0;
    if (plan) {
        // The nodes stay on the same points of the world: what the spline leaves does not move with the boat.
        const { side, cell } = plan.spec;
        firstX = (Math.round(cx / cell) - side / 2) * cell - cx;
        firstZ = (Math.round(cz / cell) - side / 2) * cell - cz;
        waveUniforms.side.value = side;
        waveUniforms.cell.value = cell;
        waveUniforms.first.value.set(firstX, firstZ);
    }
    let n = 0, direct = 0, grid = 0;
    for (const [set, w] of [[sea.before, 1 - weight], [sea.after, weight]] as const) {
        if (w === 0) continue;
        const count = Math.min(set.amplitude.length, SLOTS - n);
        if (count < set.amplitude.length) {
            console.warn(`[waves] more than ${SLOTS} components: ${set.amplitude.length - count} left out`);
        }
        for (let i = 0; i < count; i++, n++) {
            const psi = (set.kN[i] * -cz + set.kE[i] * cx - set.omega[i] * t + set.phase[i]) % (2 * Math.PI);
            if (plan && set.k[i] <= plan.kMax) {
                const kx = set.kE[i], kz = -set.kN[i], c = plan.spec.cell;
                gridSlots[grid++].set((w * set.amplitude[i]) / (splineShare(kx * c) * splineShare(kz * c)), kx, kz,
                    (psi + kx * firstX + kz * firstZ) % (2 * Math.PI));
            } else {
                directSlots[direct].set(w * set.amplitude[i], set.kN[i], set.kE[i], psi).toArray(directTexel, 4 * direct);
                direct++;
            }
        }
    }
    waveUniforms.direct.value = direct;
    waveUniforms.grid.value = grid;
    seaBound.value = heightBound(sea);
}

const RUN = 16;
/** The heights of the grid's nodes: each invocation makes RUN nodes of a row, only within the reach of the
 *  fade. Along the row a component is cos(ψ + iθ), made from the two nodes before: 2 cos θ · cₙ − cₙ₋₁. */
const gridKernel = Fn(() => {
    const u = waveUniforms;
    const perRow = u.side.div(uint(RUN));
    const row = instanceIndex.div(perRow).toVar(), at = instanceIndex.mod(perRow).mul(uint(RUN)).toVar();
    const p: any = vec2(float(at), float(row)).mul(u.cell).toVar();        // from node (0, 0)
    // The nearest point of the run to the vessel: past the reach nobody reads it.
    const q: any = p.add(u.first), end = u.cell.mul(RUN - 1);
    const dx = max(max(q.x, q.x.add(end).negate()), 0);
    If(length(vec2(dx, q.y)).greaterThan(u.fadeRadius.add(u.cell.mul(3))), () => { Return(); });
    const sums = Array.from({ length: RUN }, () => float(0).toVar());
    Loop({ start: int(0), end: u.grid, condition: '<' }, ({ i }: { i: any }) => {
        const c: any = gridNodes.element(i).toVar();
        const psi = c.y.mul(p.x).add(c.z.mul(p.y)).add(c.w).toVar(), theta = c.y.mul(u.cell).toVar();
        const twice = cos(theta).mul(2).toVar();
        const a: any = c.x.mul(cos(psi)).toVar(), b: any = c.x.mul(cos(psi.add(theta))).toVar();
        for (let k = 0; k < RUN; k += 2) {
            sums[k].addAssign(a);
            sums[k + 1].addAssign(b);
            if (k + 2 < RUN) {
                a.assign(twice.mul(b).sub(a));
                b.assign(twice.mul(a).sub(b));
            }
        }
    });
    const base = row.mul(u.side).add(at).toVar();
    sums.forEach((s, k) => gridHeights.element(base.add(uint(k))).assign(s));
})().compute((MAX_SIDE * MAX_SIDE) / RUN);

let made = false;
/** The grid of this frame's sea on the GPU: after writeSea, before anything of the frame reads the sea. */
export function makeSeaGrid(renderer: { compute(node: unknown, count: number): unknown }): void {
    if ((waveUniforms.grid.value as number) === 0 && made) return;      // once also with no grid: its buffer exists
    made = true;
    const side = waveUniforms.side.value as number;
    void renderer.compute(gridKernel, (side * side) / RUN);
}

/** The weights of the cubic B-spline and of its derivative (× the cell) at t in [0, 1) of a cell. */
const spline = (t: any): { w: any; d: any } => {
    const t2 = t.mul(t), t3 = t2.mul(t), s = t.oneMinus();
    return {
        w: vec4(s.mul(s).mul(s), t3.mul(3).sub(t2.mul(6)).add(4), t3.mul(-3).add(t2.mul(3)).add(t.mul(3)).add(1), t3).div(6).toVar(),
        d: vec4(s.mul(s).mul(-0.5), t2.mul(1.5).sub(t.mul(2)), t2.mul(-1.5).add(t).add(0.5), t2.mul(0.5)).toVar(),
    };
};

// The sea: returns vec3(η, ∂η/∂X_n, ∂η/∂Y_n) at three.js world xz, with the vessel-centred fade on all
// three: the spline of the grid, plus the components that are not on it, from the vessel.
export const waveSurface = Fn(([xz]: [any]) => {
    const u = waveUniforms;
    const fromVessel: any = xz.sub(u.center).toVar();
    // three.js → NED: X_n = −z, Y_n = +x.
    const xN = fromVessel.y.negate().toVar(), yE = fromVessel.x.toVar();
    const acc = vec3(0, 0, 0).toVar();
    const fade = clamp(u.fadeRadius.sub(length(fromVessel)).div(u.fadeRadius.sub(WAVE_FULL_RADIUS)), 0, 1).toVar();
    // Only where the fade leaves something: beyond it is most of the visible water from a low camera.
    If(fade.greaterThan(0), () => {
        If(u.grid.greaterThan(int(0)), () => {
            const c: any = fromVessel.sub(u.first).div(u.cell).toVar(), c0: any = floor(c).toVar();
            const x = spline(c.x.sub(c0.x)), z = spline(c.y.sub(c0.y));
            const corner = uint(c0.y).sub(uint(1)).mul(u.side).add(uint(c0.x)).sub(uint(1)).toVar();
            const h = float(0).toVar(), hx = float(0).toVar(), hz = float(0).toVar();
            (['x', 'y', 'z', 'w'] as const).forEach((lane, k) => {
                const o = corner.add(u.side.mul(uint(k))).toVar();
                const nodes: any = vec4(...[0, 1, 2, 3].map((i) => gridHeights.element(o.add(uint(i))) as any) as [any, any, any, any]).toVar();
                const along = nodes.dot(x.w).toVar();
                h.addAssign(along.mul(z.w[lane]));
                hx.addAssign(nodes.dot(x.d).mul(z.w[lane]));
                hz.addAssign(along.mul(z.d[lane]));
            });
            acc.assign(vec3(h, hz.div(u.cell).negate(), hx.div(u.cell)));
        });
        Loop({ start: int(0), end: u.direct, condition: '<' }, ({ i }: { i: any }) => {
            const c: any = directNodes.element(i).toVar();   // (a, kN, kE, ψ at the vessel)
            const psi = c.y.mul(xN).add(c.z.mul(yE)).add(c.w).toVar();
            // η += a cos ψ; ∂η/∂X_n −= a kN sin ψ; ∂η/∂Y_n −= a kE sin ψ.
            const s = c.x.mul(sin(psi)).negate().toVar();
            acc.addAssign(vec3(c.x.mul(cos(psi)), s.mul(c.y), s.mul(c.z)));
        });
    });
    return acc.mul(fade);
});

// World-space macro normal from the one-pass gradient: y = η(x_w, z_w) with x_w = Y_n,
// z_w = −X_n, so ∂η/∂x_w = ∂η/∂Y_n, ∂η/∂z_w = −∂η/∂X_n and n = normalize(−∂η/∂x_w, 1, −∂η/∂z_w).
export const macroNormal = Fn(([xz]: [any]) => {
    const s: any = waveSurface(xz);
    return normalize(vec3(s.z.negate(), float(1), s.y));
});
