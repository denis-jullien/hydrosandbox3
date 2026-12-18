// Flight-card helpers: NED yaw rate from the VN-300's body rates, and when a measured value is
// far enough from its setpoint to highlight.

/** NED yaw rate ψ̇ (rad/s) from body FSD rates ω = [p, q, r] (rad/s) and roll φ / pitch θ (rad). */
export function yawRate(omega: readonly number[], roll: number, pitch: number): number {
    const q = omega[1] ?? 0;
    const r = omega[2] ?? 0;
    return (q * Math.sin(roll) + r * Math.cos(roll)) / Math.cos(pitch);
}

/** Highlight threshold per setpoint key, display units (m, °, m/s, °/s). */
export const TOLERANCE: Record<string, number> = {
    height: 0.05, pitch: 1, roll: 2, speed: 0.5, turn_rate: 3,
};

export function offTarget(key: string, actual: number | undefined, target: number | undefined): boolean {
    const tol = TOLERANCE[key];
    if (tol === undefined || actual === undefined || target === undefined) return false;
    if (!Number.isFinite(actual) || !Number.isFinite(target)) return false;
    return Math.abs(actual - target) > tol;
}
