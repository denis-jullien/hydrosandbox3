// Exposure for takram's physical sky radiance by sun elevation, measured on /viewer (default
// camera, mean scene luma target 110 by day → 95 at 12°, 80 at 6°, 55 at 2°, 35 at the horizon,
// 25 in deep twilight, measured at −5°, the slider's lowest elevation). Night
// knots (real-time mode, with moonlight): −9° ≈ luma 20, −12° ≈ 15, −18° ≈ luma 3 (moonlit sea, moon and
// stars); below −18° the curve clamps. The user's exposure
// slider multiplies this.
export const ATMOSPHERE_EXPOSURE_KNOTS: readonly (readonly [number, number])[] = [
    [-18, 260000], [-12, 220000], [-9, 5500], [-5, 45.9], [0, 9.84], [2, 9.53], [6, 9.03], [12, 7.47], [20, 6.87], [35, 4.36], [60, 3.06], [90, 2.66],
];
export function atmosphereExposure(elevDeg: number): number {
    const k = ATMOSPHERE_EXPOSURE_KNOTS;
    if (elevDeg <= k[0][0]) return k[0][1];
    if (elevDeg >= k[k.length - 1][0]) return k[k.length - 1][1];
    let i = 1;
    while (k[i][0] < elevDeg) i++;
    const [e0, x0] = k[i - 1];
    const [e1, x1] = k[i];
    const t = (elevDeg - e0) / (e1 - e0);
    return Math.exp(Math.log(x0) + t * (Math.log(x1) - Math.log(x0)));
}
