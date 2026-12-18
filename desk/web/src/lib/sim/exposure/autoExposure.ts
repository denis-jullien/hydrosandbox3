// Auto exposure (eye adaptation) for the Atmosphere sky: the scene's mean log-luminance (before
// exposure, read back from a small luminance pass) against the mean a clear sky gives at this sun
// height (measured table). A clear sky keeps the measured exposure curve exactly; clouds pull the
// exposure towards clear-sky brightness, limited to ±2 EV so night stays dark and sunsets stay moody.

export const AUTO_EXPOSURE_RANGE_EV = 2;
const ADAPTATION_TIME_S = 1;

/** Mean ln(luminance) of a clear-sky frame by sun elevation, measured on /viewer (default camera,
 *  Lake Geneva, sun azimuth 180°; night points from the real-time sun on 2026-09-26). */
export const CLEAR_LOG_LUMINANCE_KNOTS: readonly (readonly [number, number])[] = [
    [-18, -18.4], [-12, -17.24], [-9, -14.15], [-5, -10.7], [0, -6.33], [2, -5.53], [6, -4.67],
    [12, -4.07], [20, -3.59], [35, -3.14], [60, -2.77], [90, -2.66],
];

export function clearLogLuminance(elevDeg: number): number {
    const k = CLEAR_LOG_LUMINANCE_KNOTS;
    if (elevDeg <= k[0][0]) return k[0][1];
    if (elevDeg >= k[k.length - 1][0]) return k[k.length - 1][1];
    let i = 1;
    while (k[i][0] < elevDeg) i++;
    const [e0, l0] = k[i - 1];
    const [e1, l1] = k[i];
    return l0 + ((elevDeg - e0) / (e1 - e0)) * (l1 - l0);
}

/** Exposure factor that brings the scene to clear-sky brightness, clamped to ±RANGE EV. */
export function adaptationTarget(meanLogLuminance: number, elevDeg: number): number {
    if (!Number.isFinite(meanLogLuminance)) return 1;
    const lim = AUTO_EXPOSURE_RANGE_EV * Math.LN2;
    const d = Math.min(lim, Math.max(-lim, clearLogLuminance(elevDeg) - meanLogLuminance));
    return Math.exp(d);
}

/** Eases the factor towards the target in log space (time constant ≈ 1 s). */
export function smoothAdaptation(current: number, target: number, dt: number): number {
    const a = 1 - Math.exp(-Math.max(0, dt) / ADAPTATION_TIME_S);
    return Math.exp(Math.log(current) + a * (Math.log(target) - Math.log(current)));
}

/** Mean of channel 0 of an interleaved read-back buffer (stride = channels per texel). */
export function meanOfChannel(data: ArrayLike<number>, stride: number): number {
    const n = Math.floor(data.length / stride);
    if (n === 0) return Number.NaN;
    let sum = 0;
    for (let i = 0; i < n; i++) sum += data[i * stride];
    return sum / n;
}
