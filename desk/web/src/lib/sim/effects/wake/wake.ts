// The spectral wake's owner: the bands for the render quality and the device (FFT self-test first:
// until it passes the wake stays off; a failed workgroup FFT rebuilds once on the radix-2 FFT at the
// sizes it was costed at), the forcing floor at the strut band's cell, the strip forces of the plant
// (`/fcs/view/loads`), each frame the forcing elements (lift, struts, hull), the band steps, and the water's
// uniforms (waterHooks.wakeBands); a readback of η at the struts for the spray's contact.
import { Matrix4, Vector3, type Object3D } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import type { CraftSceneMsg } from '$lib/vessel/scene';
import { watchTopics } from '$lib/ros/topics';
import { BLANK_BAND, wakeBands, type BandSlot } from '$lib/sim/effects/waterHooks';
import { get } from 'svelte/store';
import { deviceWorkgroupStorage } from '$lib/sim/webgpu';
import { activeStrut } from '$lib/sim/stores/wakeStatus';
import { FFT, GlobalFFT, type FftLike, type Lanes } from './fft';
import { GpuBand, bandOrigin, bandsFor, lanesOf, sigmaFloor, smoothForward, substepsFor, type BandSpec } from './band';
import { hullElements, liftElements, offsetF32, packElements, staleFade, stripsOfScene, strutElements, type HullLift, type HullMapLike, type StripSet, type StrutContact, type WakeElement } from './forcing';
import { MAX_ELEMENTS, SPONGE_RING } from './params';

/** The body frame on `/tf` (FSD), the parent of the frames of the craft (tfTracker.ts). */
const BODY_TF_FRAME = 'base_link_fsd';

export const shouldClear = (jumped: boolean, epoch: number, lastEpoch: number): boolean => jumped || epoch !== lastEpoch;

/** The topic whose epoch tells a reset of the plant: PlantRun (latched), which the plant sends again
 *  at each reset with the new epoch (hs_plant/plant_node.py `_on_reset` → `_publish_run`), so the
 *  page does not decode PlantTruth at the plant rate for it (ruling R-T11c). */
export const EPOCH_TOPIC = '/fcs/plant/run';
/** The strip forces of the solver (hs_interfaces/ViewLoads). */
export const LOADS_TOPIC = '/fcs/view/loads';
/** Each epoch of the plant to `onEpoch`; the returned stop ends the watch. */
export const watchEpoch = (onEpoch: (epoch: number) => void): (() => void) =>
    watchTopics((t) => t === EPOCH_TOPIC, (_t, m: { epoch: number }) => onEpoch(Number(m.epoch)));

/** What the spray sees of the wake: nothing while foam & wake is at 0 (no band drains the splash
 *  buffer then, and the hidden wake is no surface to land on) or before the bands are ready. */
export const wakeForSpray = <T extends { ready: boolean }>(level: number, w: T | null | undefined): T | null =>
    level > 0 && w?.ready ? w : null;

/** Stopped below 0.2 m/s for 5 / γ0 = 250 s: the field has decayed (e^{−5}); until then its waves still move. */
export const wakeIdle = (speed: number, stoppedFor: number): boolean => speed < 0.2 && stoppedFor > 250;

interface ViewLoadsMsg { stamp: { sec: number; nanosec: number }; epoch: number; strip_force_n: Float32Array; hull_lift_n?: Float32Array; hull_point_m?: Float32Array; hull_width_m?: Float32Array }

export interface WakeInput {
    dt: number; boat: Vector3; velocity: Vector3; angular: Vector3; vessel: Object3D;
    /** The hull map, its pose and whether it touches the sea (hullWet, tested once a frame for the wake
     *  and the trail). */
    emitters: readonly (StrutContact & { id: number })[]; hull: { map: HullMapLike; pose: Matrix4; wet: boolean } | null;
    seaHeight(x: number, z: number): number;
    depth: number; simT: number;
    /** The scene of the vessel (its lattice), and the water density of the run (kg/m³). */
    scene: CraftSceneMsg | null; densityKgm3: number;
    jumped: boolean; heightOn: boolean;
    /** The spray runs: its landing momentum forces the strut band. */
    splashOn: boolean;
}

export class SpectralWake {
    ready = false;
    readonly bands: GpuBand[] = [];
    private readonly slots: BandSlot[] = [];
    private loads: { t: number; epoch: number; force: ArrayLike<number>; hull: HullLift | null } | null = null;
    private readonly stopLoads: () => void;
    private strips: StripSet | null = null;
    private stripsOf: CraftSceneMsg | null = null;
    private forward: [number, number] = [0, 0];
    private origins: [number, number][] = [];
    private lastEpoch = Number.NaN;
    private readonly els: WakeElement[] = [];
    private readonly packed = new Float32Array(8 * MAX_ELEMENTS);
    private links = new Map<string, Object3D>();
    private linksOf: Object3D | null = null;
    private readonly pts = new Float32Array(16);
    private readonly ptsWorld: { x: number; z: number }[] = [];
    private epoch = 0;
    private readonly stopEpoch: () => void;
    private stoppedFor = 0;
    private checkFrames = 3;
    private warnedNoLoads = false;
    /** The forcing floor (m): the strut band's cell. */
    private sigmaMin = 0.06;
    /** Bumped by each build and by dispose: a stale self-test result is ignored. */
    private generation = 0;
    private readonly quality: QualityLevel;
    private readonly renderer: WebGPURenderer;

    /** `strut`: a strut grid chosen in the Graphics panel (else the quality's default). */
    constructor(renderer: WebGPURenderer, quality: QualityLevel, private readonly onGpuError: (message: string) => void, strut?: 1024 | 2048) {
        this.quality = quality;
        this.renderer = renderer;
        this.build(bandsFor(quality, { workgroupStorage: get(deviceWorkgroupStorage), workgroupFFT: true }, strut), (n, lanes) => new FFT(n, lanes), false);
        this.stopLoads = watchTopics((t) => t === LOADS_TOPIC, (_t, m: ViewLoadsMsg) => {
            this.loads = { t: m.stamp.sec + m.stamp.nanosec * 1e-9, epoch: m.epoch, force: m.strip_force_n,
                hull: m.hull_lift_n?.length && m.hull_point_m && m.hull_width_m ? { lift: m.hull_lift_n, point: m.hull_point_m, width: m.hull_width_m } : null };
        });
        this.stopEpoch = watchEpoch((epoch) => { this.epoch = epoch; });
    }

    /** Builds the bands (one FFT per size and count of lanes), puts their textures in the slots, self-tests the FFTs; a
     *  failed workgroup FFT rebuilds once on GlobalFFT at the sizes it was costed at. */
    private build(specs: BandSpec[], makeFft: (n: number, lanes: Lanes) => FftLike, fallback: boolean): void {
        this.ready = false;
        activeStrut.set(null);
        wakeBands.forwardF64 = null;
        this.restoreBlanks();
        for (const b of this.bands) b.dispose();
        this.bands.length = 0; this.slots.length = 0; this.origins.length = 0;
        const ffts = new Map<string, FftLike>();
        for (const spec of specs) {
            const lanes = lanesOf(spec.split), key = `${spec.n}/${lanes}`;
            const fft = ffts.get(key) ?? makeFft(spec.n, lanes);
            ffts.set(key, fft);
            const slot = spec.split === 'broad' ? wakeBands.broad : wakeBands.strut;
            const band = new GpuBand(spec, fft);
            slot.tex.value = band.texture;
            slot.n.value = spec.n;
            this.slots.push(slot);
            this.bands.push(band);
            this.origins.push([Number.NaN, Number.NaN]);
        }
        this.sigmaMin = sigmaFloor(specs);
        const gen = ++this.generation;
        // A self-test that throws (a failed readback) counts as failed: the same fallback, never a silent off.
        void Promise.all([...ffts.values()].map((f) => f.selfTest(this.renderer))).then(
            (ok) => ok.every(Boolean),
            (e) => { console.error('[wake] FFT self-test did not run:', e); return false; },
        ).then((passed) => {
            if (gen !== this.generation) return;
            if (passed) {
                this.ready = true;
                const strut = specs.find((s) => s.split === 'strut');
                activeStrut.set(strut ? { n: strut.n, dx: strut.dx } : null);
                return;
            }
            if (fallback) { console.error('[wake] FFT self-test failed: the wake stays off'); activeStrut.set('off'); return; }
            console.error('[wake] workgroup FFT self-test failed: the radix-2 FFT at the old sizes');
            this.build(bandsFor(this.quality, { workgroupStorage: 0, workgroupFFT: false }), (n, lanes) => new GlobalFFT(n, lanes), true);
        });
    }

    /** The slots this wake's bands hold go back to the blank texture (and its size). */
    private restoreBlanks(): void {
        for (const [i, s] of this.slots.entries()) if (s.tex.value === this.bands[i]?.texture) { s.tex.value = BLANK_BAND; s.n.value = 4; }
    }

    private linkWorld = (name: string): Matrix4 | null => this.links.get(name)?.matrixWorld ?? null;

    /** The links of the vessel of `/fcs/scene` by frame name (scene.ts: `userData.sceneFrame`). The
     *  scene is body FSD: the frame `base_link_fsd` of a panel is the body frame of the scene. Done
     *  again when the links have left the vessel group (a new scene replaced the vessel). */
    private indexLinks(vessel: Object3D): void {
        const first = this.links.values().next().value;
        let attached = false;
        for (let n: Object3D | null | undefined = first; n; n = n.parent) if (n === vessel) attached = true;
        if (this.linksOf === vessel && attached) return;
        this.linksOf = vessel;
        this.links.clear();
        vessel.traverse((o) => {
            const frame = o.userData.sceneFrame as string | undefined;
            if (frame === undefined) return;
            this.links.set(frame, o);
            if (o.userData.sceneKind === 'body') this.links.set(BODY_TF_FRAME, o);
        });
    }

    step(renderer: WebGPURenderer, f: WakeInput): void {
        const on = this.ready;
        for (const s of this.slots) s.on.value = on ? 1 : 0;
        wakeBands.height.value = f.heightOn ? 1 : 0;
        if (!on) return;
        // The first frames' kernels compile now: WebGPU reports their errors asynchronously.
        const device = (renderer as any).backend?.device;
        const scoped = this.checkFrames > 0 && !!device;
        if (scoped) { this.checkFrames--; device.pushErrorScope('validation'); }
        try {
            this.advance(renderer, f);
        } finally {
            if (scoped) device.popErrorScope().then((e: { message: string } | null) => { if (e) this.onGpuError(e.message); }, () => {});
        }
    }

    private advance(renderer: WebGPURenderer, f: WakeInput): void {
        if (shouldClear(f.jumped, this.epoch, this.lastEpoch)) {
            for (const b of this.bands) b.clear(renderer);
            this.origins = this.origins.map(() => [Number.NaN, Number.NaN]);
        }
        this.lastEpoch = this.epoch;
        const speedNow = Math.hypot(f.velocity.x, f.velocity.z);
        this.stoppedFor = speedNow < 0.2 ? this.stoppedFor + f.dt : 0;
        if (wakeIdle(speedNow, this.stoppedFor)) return;          // the textures keep the decayed field
        this.indexLinks(f.vessel);
        // Forcing elements (world).
        this.els.length = 0;
        if (f.scene !== this.stripsOf) {
            this.stripsOf = f.scene;
            this.strips = f.scene ? stripsOfScene(f.scene) : null;
        }
        const body = this.linkWorld(BODY_TF_FRAME);
        if (!this.loads && !this.warnedNoLoads && f.simT > 5) {
            this.warnedNoLoads = true;
            console.info(`[wake] no ${LOADS_TOPIC} from the plant: foil lift omitted (struts and hull still force the wake)`);
        }
        if (this.strips && this.loads && this.loads.epoch === this.epoch && body) {
            liftElements(this.strips, this.loads.force, staleFade(f.simT - this.loads.t), f.densityKgm3, body, this.linkWorld,
                f.seaHeight, this.els, this.sigmaMin);
        }
        if (this.loads?.hull && this.loads.epoch === this.epoch && body) {
            hullElements(this.loads.hull, staleFade(f.simT - this.loads.t), f.densityKgm3, body, this.els, this.sigmaMin);
        }
        strutElements(f.emitters, this.els, this.sigmaMin);
        const wet = f.hull?.wet ?? false;
        this.forward = smoothForward(this.forward, f.velocity.x, f.velocity.z, f.dt);
        wakeBands.forwardF64 = [this.forward[0], this.forward[1]];
        const speed = Math.hypot(f.velocity.x, f.velocity.z);
        this.bands.forEach((band, i) => {
            const [ox, oz] = bandOrigin(f.boat.x, f.boat.z, this.forward[0], this.forward[1], band.spec);
            const prev = this.origins[i];
            let shift: [number, number] = Number.isNaN(prev[0]) ? [0, 0] : [ox - prev[0], oz - prev[1]];
            // A move beyond the sponge ring (steps skipped: the level back from 0, a hitch) would wrap the
            // old periodic field into the box: start afresh instead.
            if (Math.hypot(shift[0], shift[1]) > SPONGE_RING * band.spec.n * band.spec.dx) {
                band.clear(renderer);
                shift = [0, 0];
            }
            this.origins[i] = [ox, oz];
            const count = packElements(this.els, ox, oz, this.packed);
            const hull = wet && f.hull ? {
                data: f.hull.map.data, x0: f.hull.map.x0, z0: f.hull.map.z0, cell: f.hull.map.cell,
                toMap: new Matrix4().copy(f.hull.pose).invert().multiply(new Matrix4().makeTranslation(ox, 0, oz)),
                fromMap: new Matrix4().makeTranslation(-ox, 0, -oz).multiply(f.hull.pose),
                originX: ox, originZ: oz,
            } : null;
            band.step(renderer, {
                dt: f.dt, substeps: substepsFor(speed, f.dt, band.spec.dx),
                shift, velocity: [f.velocity.x, f.velocity.z], elements: this.packed, count, depth: f.depth, hull,
                splash: f.splashOn && band.spec.split === 'strut',
            });
            const slot = this.slots[i];
            slot.origin.value.set(ox, oz);
            slot.originF64 = [ox, oz];
            // The fine tile (placed by Water in the main stage, before this stage) samples through this
            // frame's origin: a last-frame origin trailed the strut V by the frame's travel.
            const box = wakeBands.fineBox.value;
            if (box.z > 0) slot.fine.value.set(offsetF32(box.x, ox), offsetF32(box.y, oz));
            slot.dx.value = band.spec.dx;
        });
        this.strutAt.clear();
        for (const e of f.emitters) this.strutAt.set(e.id, { x: e.point.x, z: e.point.z });
        if (this.frames++ % 6 === 0) this.readback(renderer, f.emitters);   // the contact moves slowly
    }
    private frames = 0;
    /** Each strut's latest waterline point (by id) and its read-back η (by id). */
    private readonly strutAt = new Map<number, { x: number; z: number }>();
    private readonly etaById = new Map<number, number>();

    /** The wake's η at the strut nearest (x, z) (within 0.5 m of its latest point), matched by id to
     *  the last readback: the spray's contact adds it. */
    heightNear(x: number, z: number): number {
        let id = -1, d2 = 0.25;
        for (const [k, p] of this.strutAt) {
            const d = (p.x - x) ** 2 + (p.z - z) ** 2;
            if (d < d2) { d2 = d; id = k; }
        }
        return id < 0 ? 0 : this.etaById.get(id) ?? 0;
    }

    private pending = false;
    private readback(renderer: WebGPURenderer, struts: readonly (StrutContact & { id: number })[]): void {
        if (this.pending) return;
        const n = Math.min(struts.length, 8);
        this.ptsWorld.length = 0;
        for (let j = 0; j < n; j++) this.ptsWorld.push({ x: struts[j].point.x, z: struts[j].point.z });
        this.pending = true;
        const reads = this.bands.map((band, i) => {
            const [ox, oz] = this.origins[i];
            for (let j = 0; j < n; j++) { this.pts[2 * j] = offsetF32(this.ptsWorld[j].x, ox); this.pts[2 * j + 1] = offsetF32(this.ptsWorld[j].z, oz); }
            return band.sample(renderer, this.pts, n);
        });
        const ids = struts.slice(0, n).map((e) => e.id);
        // A read the renderer's teardown aborts (a hot reload's remount, a device loss) is dropped: the
        // last η stays, the next read runs.
        void Promise.all(reads).then((vals) => {
            ids.forEach((id, j) => this.etaById.set(id, vals.reduce((s, v) => s + (v[j] ?? 0), 0)));
        }, () => {}).finally(() => { this.pending = false; });
    }

    clear(renderer: WebGPURenderer): void {
        for (const b of this.bands) b.clear(renderer);
    }

    dispose(): void {
        this.generation++;
        activeStrut.set(null);
        wakeBands.forwardF64 = null;
        for (const s of this.slots) s.on.value = 0;
        this.restoreBlanks();
        wakeBands.fineBox.value.z = -1;
        this.stopLoads();
        this.stopEpoch();
        for (const b of this.bands) b.dispose();
    }
}
