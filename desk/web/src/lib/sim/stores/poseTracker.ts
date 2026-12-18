// Vessel-pose tracker with velocity extrapolation.
//
// Subscribes to `/tf` (tf2_msgs/TFMessage, CDR) and keeps the `map → base_link` transform
// (ENU translation, FLU → ENU rotation, sim-time stamp), converted to the vessel group's pose by
// `vesselPoseFromTf` (coord.ts); a stamp that goes back clears the kept packets. Keeps the last packets, computes vessel velocity from (Δposition / Δsim_t).
// `sample(wallNow)` returns an interpolated pose at the current wall
// clock — used by the Vessel component's frame loop so motion is
// smooth even when packets arrive in clusters (NMPC solve jitter).
//
// Why a custom store instead of reading from telemetry.ts's flat
// `latestValues`: we need raw packet sim_t for velocity calc, and we
// want a per-frame interpolated sample rather than the last anchor.

import { writable, get } from 'svelte/store';
import { Vector3, Quaternion } from 'three';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';
import { vesselPoseFromTf } from '$lib/sim/coord';

const TOPIC = '/tf';

// Render buffer config — keep the last RENDER_BUFFER_SIZE packets
// and render at (renderNowSec − RENDER_DELAY_S). With packets at
// 100 Hz (10 ms apart) and 30 ms delay, the buffer always has 2-3
// packets bracketing the render time, so we always INTERPOLATE
// between two known samples — never extrapolate. This eliminates
// extrapolation jitter at the cost of a constant ~30 ms visual lag
// (invisible to the eye).
const RENDER_BUFFER_SIZE = 32;     // ~320 ms of packets at 100 Hz
export const RENDER_DELAY_S = 0.030;      // 3× the packet interval

interface PoseAnchor {
    /** Anchor position in three.js world frame (vessel-Godot ≡ three.js Y-up). */
    positionThree: Vector3;
    /** Anchor orientation in three.js frame. */
    quaternionThree: Quaternion;
    /** Sim time stamped by the sim (header.stamp). */
    simT: number;
    /** Wall time we received the packet. */
    wallT: number;
}

interface TrackerState {
    /** Ring of recent packets, oldest → newest. */
    buffer: PoseAnchor[];
    /**
     * EMA-smoothed offset between sim and wall clocks: (simT − wallT).
     * Used to map renderNowSec (wall clock) to the sim-time domain
     * the buffer is indexed by. NaN until the first packet lands.
     */
    simWallOffset: number;
}

const INITIAL: TrackerState = {
    buffer: [],
    simWallOffset: NaN,
};

export interface RenderTimingState {
    renderSimT: number | null;
    newestSimT: number | null;
    /** renderSimT - newestSimT; normally about -30 ms. */
    offsetToLatestMs: number | null;
    /** Actual interval supplied by the render loop for the latest frame. */
    frameTimeMs: number | null;
    /** The sim's real-time factor (measuredSimRate over the buffered poses); null until measurable. */
    simRate: number | null;
}

const TIMING_INITIAL: RenderTimingState = {
    renderSimT: null,
    newestSimT: null,
    offsetToLatestMs: null,
    frameTimeMs: null,
    simRate: null,
};
const renderTimingWritable = writable<RenderTimingState>(TIMING_INITIAL);
export const renderTiming = { subscribe: renderTimingWritable.subscribe };

// Small errors are reconciled smoothly (never behind the last frame). A clock
// far behind (a dropped render frame, a paused tab) jumps to the fixed-delay
// target; a small lead holds until the sim catches up; a large one (a restart)
// jumps back (BACK_SNAP_S).
const RECONCILE_RATE = 8.0;
const MIN_HARD_SYNC_DRIFT_S = 0.020;

/** A buffered pose's clocks: its sim stamp and its arrival (wall, s). */
export interface ClockPacket { simT: number; wallT: number }

/** The sim's rate: sim seconds per wall second over the buffered poses; null until they span 0.1 s
 *  of wall time. */
export function measuredSimRate(buffer: readonly ClockPacket[]): number | null {
    if (buffer.length < 2) return null;
    const a = buffer[0], b = buffer[buffer.length - 1];
    const wall = b.wallT - a.wallT;
    return wall >= 0.1 ? Math.max(0, (b.simT - a.simT) / wall) : null;
}

/** The sim's rate (measuredSimRate), 1 until it can be measured. */
export function simRate(buffer: readonly ClockPacket[]): number {
    return measuredSimRate(buffer) ?? 1;
}

/** A render clock this far ahead of its target jumps back (the sim restarted); less ahead, it holds. */
const BACK_SNAP_S = 0.25;

/** The render clock one frame of `dt` (wall, s) on: advanced at the sim's rate (simRate — the ROS
 *  simulator runs at 0.1–0.8× real time here), pulled toward the newest pose − RENDER_DELAY_S but
 *  never behind its last frame (a clock advanced by wall time alone overran the newest pose and
 *  snapped back every frame or two: the boat, the waves and the spray rocked); far behind (a paused
 *  tab) it jumps forward, far ahead (a restart) back. */
export function advanceRenderClock(local: number, dt: number, buffer: readonly ClockPacket[]): number {
    const newest = buffer[buffer.length - 1].simT;
    const target = newest - RENDER_DELAY_S;
    if (isNaN(local)) {
        local = target;
    } else {
        const frameDt = Number.isFinite(dt) && dt > 0 ? dt : 0;
        const step = simRate(buffer) * frameDt;
        local += step;

        const packetDt = buffer.length >= 2
            ? Math.max(0, newest - buffer[buffer.length - 2].simT)
            : 0;
        const hardSyncDrift = Math.max(
            MIN_HARD_SYNC_DRIFT_S,
            2 * packetDt,
        );
        const error = target - local;
        if (error > hardSyncDrift || error < -BACK_SNAP_S) {
            local = target;
        } else {
            const alpha = 1 - Math.exp(-frameDt * RECONCILE_RATE);
            local += Math.max(-step, alpha * error);
        }
    }
    // Do not advance waves beyond the newest pose or retain a time older
    // than the ring. sampleAt() applies the same bounds to the vessel pose.
    return Math.min(newest, Math.max(buffer[0].simT, local));
}

/** The sim time a frame advanced (the render clock's step, s): the water effects' step, at most
 *  `max`; nothing on the first frame, a paused sim or a clock gone back (a restart). */
export function frameSimDt(now: number, prev: number | null, max = 0.05): number {
    if (prev === null || !(now > prev)) return 0;
    return Math.min(max, now - prev);
}

function rosStampSeconds(stamp: { sec: number; nanosec: number }): number {
    return stamp.sec + stamp.nanosec * 1e-9;
}

function createPoseTracker() {
    const { subscribe, set } = writable<TrackerState>({ ...INITIAL });

    let state: TrackerState = { ...INITIAL };

    // Per-packet diagnostic log. 0 = disabled (default); set > 0
    // when chasing pose-stream issues (e.g. publish-rate aliasing or
    // packet bursts). Logs every Nth packet via console.log.
    const DIAG_EVERY = 0;
    let diagCounter = 0;

    // Local sim clock — single source of truth for "when are we
    // rendering". Advanced by the real frame dt × the sim's rate via
    // `tick(dt)` (advanceRenderClock) and pulled toward `newest packet
    // simT − RENDER_DELAY_S` at RECONCILE_RATE, never back. Both Vessel (boat pose) and Water (wave_t)
    // read this so they stay phase-locked. NaN until first tick.
    let localSimT = NaN;
    let lastFrameTimeMs: number | null = null;
    // Last frame id that called tick — used to dedup multi-caller
    // ticks within the same render frame. Frame id is the rAF
    // timestamp rounded to 1ms.
    let lastTickFrameMs = -1;

    function publishTiming(newest: number | null): void {
        const render = Number.isFinite(localSimT) ? localSimT : null;
        renderTimingWritable.set({
            renderSimT: render,
            newestSimT: newest,
            offsetToLatestMs: (render === null || newest === null)
                ? null
                : (render - newest) * 1000,
            frameTimeMs: lastFrameTimeMs,
            simRate: measuredSimRate(state.buffer),
        });
    }

    interface TransformStamped {
        header: { stamp: { sec: number; nanosec: number }; frame_id: string };
        child_frame_id: string;
        transform: {
            translation: { x: number; y: number; z: number };
            rotation: { x: number; y: number; z: number; w: number };
        };
    }

    function applyTf(message: { transforms: TransformStamped[] }) {
        for (const t of message.transforms) {
            if (t.header.frame_id === 'map' && t.child_frame_id === 'base_link') applyPacket(t);
        }
    }

    function applyPacket(message: TransformStamped) {
        const simT = rosStampSeconds(message.header.stamp);
        const wallT = performance.now() * 1e-3;
        const newPosThree = new Vector3();
        const newQuatThree = new Quaternion();
        vesselPoseFromTf(message.transform.translation, message.transform.rotation, newPosThree, newQuatThree);

        // Append packet to ring buffer; drop oldest if at capacity. A stamp that goes back (a
        // reset, a new plant process) drops the old packets first: sampleAt would hold the
        // oldest of them (the old time) until the ring was full of new ones.
        const last = state.buffer[state.buffer.length - 1];
        const buffer = last && simT < last.simT ? [] : [...state.buffer];
        buffer.push({
            positionThree: newPosThree,
            quaternionThree: newQuatThree,
            simT,
            wallT,
        });
        if (buffer.length > RENDER_BUFFER_SIZE) buffer.shift();

        // Sim-vs-wall offset EMA. Tracks the latency between sim
        // publish time and packet arrival. tau ≈ 200 ms (alpha 0.05
        // at 100 Hz). Used to map renderNowSec → sim time for buffer
        // lookup. The slight per-packet drift in offset_ema is
        // absorbed by the buffer's interpolation step — it never
        // turns into a per-frame position snap.
        const offsetThis = simT - wallT;
        let offsetEma = state.simWallOffset;
        if (isNaN(offsetEma)) {
            offsetEma = offsetThis;
        } else {
            offsetEma = offsetEma * 0.95 + offsetThis * 0.05;
        }

        state = { buffer, simWallOffset: offsetEma };
        set(state);
        publishTiming(simT);

        if (DIAG_EVERY > 0 && diagCounter % DIAG_EVERY === 0) {
            const dWallMs = buffer.length >= 2
                ? (wallT - buffer[buffer.length - 2].wallT) * 1000
                : NaN;
            console.log(
                '[poseTracker]',
                'z=', newPosThree.z.toFixed(4),
                'buffer=', buffer.length,
                'offset_ms=', (offsetEma * 1000).toFixed(2),
                'dWall_ms=', dWallMs.toFixed(2),
            );
        }
        diagCounter++;
    }

    function teardown() {
        state = { ...INITIAL };
        set(state);
        localSimT = NaN;
        lastFrameTimeMs = null;
        lastTickFrameMs = -1;
        renderTimingWritable.set(TIMING_INITIAL);
    }

    watchTopics((topic) => topic === TOPIC, (_topic, message) => applyTf(message));

    rosConnection.subscribe((s) => {
        if (!s.connected) teardown();
    });

    /**
     * Sample the vessel pose at `renderNowSec` (rAF-timestamp-based,
     * shares clock origin with packet wallT). Interpolates between
     * the two packets in the ring buffer bracketing the target sim
     * time — never extrapolates. Returns false until the buffer has
     * at least one packet.
     *
     * Target sim time = renderNowSec + offset_ema − RENDER_DELAY_S.
     * The deliberate ~30 ms delay ensures the target almost always
     * sits between two real packets (buffer has multiple packets
     * arriving at 100 Hz), so we interpolate rather than extrapolate.
     * Extrapolation produces per-packet position snaps from packet
     * arrival jitter — even small jitter × 100 packets/s shows up as
     * visible vibration. Interpolation has no such snap.
     */
    function sample(
        outPos: Vector3,
        outQuat: Quaternion,
        renderNowSec: number,
    ): boolean {
        const s = get({ subscribe });
        if (s.buffer.length === 0) return false;
        const offsetEma = isNaN(s.simWallOffset) ? 0 : s.simWallOffset;
        return sampleAt(outPos, outQuat,
            renderNowSec + offsetEma - RENDER_DELAY_S);
    }

    /**
     * Interpolate the pose at a caller-provided sim time. Lets the
     * caller maintain its own render clock (advanced by the real frame
     * `dt`, reconciled toward the newest packet's
     * `simT − RENDER_DELAY_S`) and avoid the per-frame jitter that
     * leaks through `renderNowSec + offset_ema` when packet arrival
     * timing is bursty. See Vessel.svelte for the local-sim-clock
     * pattern.
     */
    function sampleAt(
        outPos: Vector3,
        outQuat: Quaternion,
        simT: number,
    ): boolean {
        const s = get({ subscribe });
        if (s.buffer.length === 0) return false;
        if (s.buffer.length === 1) {
            outPos.copy(s.buffer[0].positionThree);
            outQuat.copy(s.buffer[0].quaternionThree);
            return true;
        }

        const buf = s.buffer;
        if (simT >= buf[buf.length - 1].simT) {
            const a = buf[buf.length - 1];
            outPos.copy(a.positionThree);
            outQuat.copy(a.quaternionThree);
            return true;
        }
        if (simT <= buf[0].simT) {
            const a = buf[0];
            outPos.copy(a.positionThree);
            outQuat.copy(a.quaternionThree);
            return true;
        }
        for (let i = buf.length - 2; i >= 0; i--) {
            if (buf[i].simT <= simT && buf[i + 1].simT > simT) {
                const a = buf[i];
                const b = buf[i + 1];
                const denom = b.simT - a.simT;
                const t = denom > 1e-9 ? (simT - a.simT) / denom : 0;
                outPos.lerpVectors(a.positionThree, b.positionThree, t);
                outQuat.slerpQuaternions(a.quaternionThree, b.quaternionThree, t);
                return true;
            }
        }
        outPos.copy(buf[buf.length - 1].positionThree);
        outQuat.copy(buf[buf.length - 1].quaternionThree);
        return true;
    }

    /** Newest packet's sim time, or null until the first packet. */
    function newestSimT(): number | null {
        const s = get({ subscribe });
        if (s.buffer.length === 0) return null;
        return s.buffer[s.buffer.length - 1].simT;
    }

    /**
     * Render delay used by the local-sim-clock pattern. Callers
     * managing their own clock reconcile toward
     * `newestSimT − renderDelay()`.
     */
    function renderDelay(): number {
        return RENDER_DELAY_S;
    }

    /**
     * Extrapolated sim time at the given render time. Used as a
     * fallback when nothing has ticked the local clock yet. Returns
     * 0 until the first pose packet arrives.
     */
    function sampleSimT(renderNowSec: number): number {
        const s = get({ subscribe });
        if (s.buffer.length === 0) return 0;
        const offsetEma = isNaN(s.simWallOffset) ? 0 : s.simWallOffset;
        return renderNowSec + offsetEma - RENDER_DELAY_S;
    }

    /**
     * Advance the local sim clock by the actual frame `dt` at the sim's
     * rate and reconcile toward `newest packet simT − RENDER_DELAY_S`
     * (advanceRenderClock).
     * Dedup'd by frame: multiple callers in the same frame get one
     * advance. Vessel.svelte is the canonical caller (runs in the
     * vessel-update stage before mainStage); Water.svelte just reads
     * the resulting value via `currentSimT()`.
     */
    function tick(dt: number): void {
        const nowMs = performance.now();
        // Skip if we already advanced this frame (within ~1 ms).
        if (Math.abs(nowMs - lastTickFrameMs) < 1) return;
        lastTickFrameMs = nowMs;
        lastFrameTimeMs = Number.isFinite(dt) && dt >= 0 ? dt * 1000 : null;
        const s = get({ subscribe });
        if (s.buffer.length === 0) {
            publishTiming(null);
            return;
        }
        const newest = s.buffer[s.buffer.length - 1].simT;
        localSimT = advanceRenderClock(localSimT, dt, s.buffer);
        publishTiming(newest);
    }

    /**
     * Current local sim time — the clock both `Vessel.sampleAt` and
     * the water shader's `u_wave_t` should index by. Falls back to
     * `sampleSimT(performance.now())` if nothing has ticked yet
     * (component mounting order race).
     */
    function currentSimT(): number {
        if (isNaN(localSimT)) {
            return sampleSimT(performance.now() * 1e-3);
        }
        return localSimT;
    }

    /**
     * The boat in NED {n} from the two newest anchors: three → NED is n = −z, e = x; the
     * velocity is Δposition / Δsim t. Null with fewer than two anchors (or equal stamps).
     */
    function latestBoat(): { n: number; e: number; vn: number; ve: number } | null {
        const buf = get({ subscribe }).buffer;
        if (buf.length < 2) return null;
        const a = buf[buf.length - 2];
        const b = buf[buf.length - 1];
        const dt = b.simT - a.simT;
        if (!(dt > 0)) return null;
        return {
            n: -b.positionThree.z,
            e: b.positionThree.x,
            vn: -(b.positionThree.z - a.positionThree.z) / dt,
            ve: (b.positionThree.x - a.positionThree.x) / dt,
        };
    }

    return {
        subscribe, sample, sampleAt, sampleSimT,
        newestSimT, renderDelay, tick, currentSimT, latestBoat,
    };
}

export const poseTracker = createPoseTracker();
