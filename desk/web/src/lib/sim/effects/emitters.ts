// Surface-piercing parts of the vessel: its lifting surfaces as the scene states them (vessel/parts: the
// foils and struts of the core — not guessed from sizes: a glb hull's thin pieces were taken for struts), visible,
// whose span crosses the water: the waterline point along its span (bisection on the exact
// surface), the flow at that point (boat velocity + ω × r) along its chord, its chord / thickness.
// Span / chord / thickness come from the vertices' principal components (struts may be raked).
import { Quaternion, Vector3, type BufferGeometry, type Mesh, type Object3D } from 'three';
import { vesselParts } from '$lib/vessel/parts';

export interface PartAxes { span: Vector3; chord: Vector3; side: Vector3; spanLength: number; chordLength: number; thickness: number; center: Vector3 }
export interface Emitter {
    /** Stable per part (its index): keys per-emitter state such as the sheet history. */
    id: number;
    point: Vector3; prev: Vector3; chordDir: Vector3; sideDir: Vector3; spanDir: Vector3;
    /** The part's lower span end (world): the strut's foot (its immersed depth for the wake). */
    bottom: Vector3;
    flowSpeed: number; chord: number; thickness: number; leeway: number; pointVelocity: Vector3;
}
type Height = (x: number, z: number) => number;

/** Eigenvectors (columns, by decreasing eigenvalue) of a symmetric 3×3 matrix (Jacobi rotations). */
function eigenSym3(m: number[][]): Vector3[] {
    const a = m.map((r) => r.slice());
    const v = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
    for (let sweep = 0; sweep < 32; sweep++) {
        let off = 0;
        for (let p = 0; p < 3; p++) for (let q = p + 1; q < 3; q++) off += a[p][q] * a[p][q];
        if (off < 1e-20) break;
        for (let p = 0; p < 3; p++) for (let q = p + 1; q < 3; q++) {
            if (Math.abs(a[p][q]) < 1e-30) continue;
            const theta = (a[q][q] - a[p][p]) / (2 * a[p][q]);
            const t = Math.sign(theta || 1) / (Math.abs(theta) + Math.sqrt(theta * theta + 1));
            const c = 1 / Math.sqrt(t * t + 1), s = t * c;
            for (let k = 0; k < 3; k++) {
                const akp = a[k][p], akq = a[k][q];
                a[k][p] = c * akp - s * akq;
                a[k][q] = s * akp + c * akq;
            }
            for (let k = 0; k < 3; k++) {
                const apk = a[p][k], aqk = a[q][k];
                a[p][k] = c * apk - s * aqk;
                a[q][k] = s * apk + c * aqk;
            }
            for (let k = 0; k < 3; k++) {
                const vkp = v[k][p], vkq = v[k][q];
                v[k][p] = c * vkp - s * vkq;
                v[k][q] = s * vkp + c * vkq;
            }
        }
    }
    return [0, 1, 2].sort((i, j) => a[j][j] - a[i][i]).map((i) => new Vector3(v[0][i], v[1][i], v[2][i]).normalize());
}

const NO_AXES = (): PartAxes => ({
    span: new Vector3(0, 1, 0), chord: new Vector3(1, 0, 0), side: new Vector3(0, 0, 1),
    spanLength: 0, chordLength: 0, thickness: 0, center: new Vector3(),
});

/** Span / chord / thickness axes from the vertices' principal components (a slanted strut's box
 *  would mix its span into its chord), extents by projection. `scale`: the mesh's own scale
 *  (a scale on the object), applied to the vertices first — the
 *  result lives in that scaled local frame. Degenerate geometry → zero lengths (never strut-like). */
export function partAxes(geometry: BufferGeometry, scale: Vector3 = new Vector3(1, 1, 1)): PartAxes {
    const pos = geometry.getAttribute('position');
    const n = pos?.count ?? 0;
    if (n < 3) return NO_AXES();
    const mean = new Vector3();
    const p = new Vector3();
    for (let i = 0; i < n; i++) mean.add(p.fromBufferAttribute(pos, i).multiply(scale));
    mean.divideScalar(n);
    const c = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
    for (let i = 0; i < n; i++) {
        p.fromBufferAttribute(pos, i).multiply(scale).sub(mean);
        const d = [p.x, p.y, p.z];
        for (let r = 0; r < 3; r++) for (let k = 0; k < 3; k++) c[r][k] += d[r] * d[k];
    }
    const axes = eigenSym3(c);
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < n; i++) {
        p.fromBufferAttribute(pos, i).multiply(scale);
        for (let k = 0; k < 3; k++) {
            const d = p.dot(axes[k]);
            lo[k] = Math.min(lo[k], d);
            hi[k] = Math.max(hi[k], d);
        }
    }
    const center = new Vector3();
    for (let k = 0; k < 3; k++) center.addScaledVector(axes[k], (lo[k] + hi[k]) / 2);
    const out: PartAxes = {
        span: axes[0], chord: axes[1], side: axes[2],
        spanLength: hi[0] - lo[0], chordLength: hi[1] - lo[1], thickness: hi[2] - lo[2], center,
    };
    const finite = [out.spanLength, out.chordLength, out.thickness, center.x, center.y, center.z].every(Number.isFinite);
    return finite ? out : NO_AXES();
}

/** The point on bottom → top where it crosses the surface (y = height(x, z)), or null. */
export function waterline(bottom: Vector3, top: Vector3, height: Height): Vector3 | null {
    const f = (p: Vector3) => p.y - height(p.x, p.z);
    let lo = bottom.clone(), hi = top.clone();
    if (f(lo) > 0) [lo, hi] = [hi, lo];
    if (f(lo) > 0 || f(hi) < 0) return null;
    const mid = new Vector3();
    for (let i = 0; i < 24; i++) {
        mid.lerpVectors(lo, hi, 0.5);
        if (f(mid) < 0) lo.copy(mid);
        else hi.copy(mid);
    }
    return mid.lerpVectors(lo, hi, 0.5).clone();
}

/** Faster than any vessel moves (m/s): a move this fast is a jump (sync, teleport), not motion. */
const MAX_PLAUSIBLE_SPEED = 40;

/** Linear and angular velocity from successive poses (the rendered vessel). A jump (a teleport, a
 *  hard sync, a hidden tab) re-primes instead of producing a velocity spike. */
export class FrameVelocity {
    readonly linear = new Vector3();
    readonly angular = new Vector3();
    private readonly p = new Vector3();
    private readonly q = new Quaternion();
    private readonly dq = new Quaternion();
    private readonly qi = new Quaternion();
    private primed = false;

    /** Returns true when the pose jumped (the caller forgets its per-frame history). */
    update(p: Vector3, q: Quaternion, dt: number): boolean {
        let jumped = false;
        if (this.primed && dt > 0) {
            const step = this.p.distanceTo(p);
            if (step > Math.max(2, 3 * this.linear.length() * dt) || step / dt > MAX_PLAUSIBLE_SPEED) {
                jumped = true;
            } else {
                this.linear.subVectors(p, this.p).divideScalar(dt);
                const dq = this.dq.copy(q).multiply(this.qi.copy(this.q).invert());
                if (dq.w < 0) dq.set(-dq.x, -dq.y, -dq.z, -dq.w);
                const s = Math.sqrt(1 - Math.min(1, dq.w * dq.w));
                const angle = 2 * Math.acos(Math.min(1, dq.w));
                if (s > 1e-6) this.angular.set(dq.x / s, dq.y / s, dq.z / s).multiplyScalar(angle / dt);
                else this.angular.set(0, 0, 0);
            }
        }
        this.p.copy(p);
        this.q.copy(q);
        this.primed = true;
        return jumped;
    }

    private simT: number | null = null;
    /** update() on the sim clock: the rendered vessel is sampled at the pose tracker's local sim time,
     *  which catches up with the packets, so a frame's motion spans the sim time that passed — the render
     *  interval overstated it on a catch-up frame (strut speeds of 30 m/s: the spray blew up). A clock
     *  standing still or stepping back keeps the last velocity. */
    updateAt(p: Vector3, q: Quaternion, simT: number): boolean {
        const dt = this.simT === null ? 0 : simT - this.simT;
        this.simT = simT;
        return this.update(p, q, dt);
    }
}

interface Part { mesh: Mesh; axes: PartAxes; scale: Vector3; prev: Vector3 | null }

function visibleInTree(o: Object3D | null): boolean {
    for (let n = o; n; n = n.parent) if (!n.visible) return false;
    return true;
}

export class Emitters {
    private readonly parts: Part[] = [];
    private readonly root: Object3D;

    constructor(root: Object3D) {
        this.root = root;
        root.updateMatrixWorld(true);
        const rootScale = root.getWorldScale(new Vector3());
        // Every lifting surface: each sprays where its span crosses the water (update); degenerate meshes skipped.
        for (const m of vesselParts(root).surfaces) {
            // The mesh's scale relative to the vessel (metres in the vessel frame).
            const scale = m.getWorldScale(new Vector3()).divide(rootScale);
            const axes = partAxes(m.geometry, scale);
            if (axes.spanLength > 0 && axes.chordLength > 0) this.parts.push({ mesh: m, axes, scale, prev: null });
        }
    }

    get size(): number {
        return this.parts.length;
    }

    /** The chords (m) of the struts: the parts whose span is more up than across in the vessel's frame. */
    strutChords(): number[] {
        this.root.updateMatrixWorld(true);
        const up = new Vector3(0, 1, 0).applyQuaternion(this.root.getWorldQuaternion(new Quaternion()));
        return this.parts.filter((p) => Math.abs(p.axes.span.clone().divide(p.scale).transformDirection(p.mesh.matrixWorld).dot(up)) > Math.SQRT1_2)
            .map((p) => p.axes.chordLength);
    }

    /** Forget the previous contact points (after a teleport: no stamp across the jump). */
    reset(): void {
        for (const p of this.parts) p.prev = null;
    }

    /** Whether every part still belongs to `root` (a reloaded robot replaces its meshes). */
    attachedTo(root: Object3D): boolean {
        return this.parts.every((p) => {
            for (let n: Object3D | null = p.mesh; n; n = n.parent) if (n === root) return true;
            return false;
        });
    }

    update(height: Height, boat: { position: Vector3; velocity: Vector3; angular: Vector3 }): Emitter[] {
        // This frame's pose: the vessel moved since three last refreshed the world matrices.
        this.root.updateMatrixWorld(true);
        const out: Emitter[] = [];
        for (let id = 0; id < this.parts.length; id++) {
            const part = this.parts[id];
            const { mesh, axes, scale } = part;
            if (!visibleInTree(mesh)) {
                part.prev = null;
                continue;
            }
            const w = mesh.matrixWorld;
            // Axes live in the scaled local frame: points → local (÷ scale) → world; a direction v in
            // that frame is world-rotated as transformDirection(v ÷ scale).
            const toWorld = (v: Vector3) => v.divide(scale).applyMatrix4(w);
            const dir = (v: Vector3) => v.clone().divide(scale).transformDirection(w);
            const half = axes.span.clone().multiplyScalar(axes.spanLength / 2);
            const bottom = toWorld(axes.center.clone().sub(half));
            const top = toWorld(axes.center.clone().add(half));
            const p = waterline(bottom, top, height);
            if (!p || !Number.isFinite(p.x + p.y + p.z)) {
                part.prev = null;
                continue;
            }
            const spanDir = dir(axes.span), chordDir = dir(axes.chord), sideDir = dir(axes.side);
            const r = p.clone().sub(boat.position);
            const pointVelocity = boat.velocity.clone().add(boat.angular.clone().cross(r));
            const flow = pointVelocity.clone().negate();                        // water relative to the part
            const along = flow.dot(chordDir), across = flow.dot(sideDir);
            out.push({
                id, point: p, prev: part.prev ?? p.clone(), bottom: bottom.y <= top.y ? bottom : top,
                chordDir: along >= 0 ? chordDir : chordDir.negate(), sideDir, spanDir,
                flowSpeed: Math.abs(along), chord: axes.chordLength, thickness: axes.thickness,
                leeway: Math.atan2(across, Math.abs(along) || 1e-9), pointVelocity,
            });
            part.prev = p.clone();
        }
        return out;
    }
}
