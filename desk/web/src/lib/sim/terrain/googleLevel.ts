// Google's 3D tiles are placed by ellipsoid height; our water is at y = 0 at the location. Rays cast
// straight down at the location and four points around it (all over water: the vessel floats there)
// find Google's sea; the median of the hits (a moored ship under one probe is ignored) is lifted to 0.

/** Local (x, z), m, of the sea probes around the location. */
export const SEA_PROBES: readonly (readonly [number, number])[] = [[0, 0], [30, 0], [-30, 0], [0, 30], [0, -30]];
export const MIN_SEA_HITS = 3;

/** The lift putting Google's sea at y = 0: minus the median of the probes' hit heights (local y at
 *  lift 0); null with fewer than MIN_SEA_HITS hits. */
export function seaLiftFrom(hits: readonly number[]): number | null {
    if (hits.length < MIN_SEA_HITS) return null;
    const s = [...hits].sort((a, b) => a - b);
    const mid = s.length >> 1;
    const median = s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
    return -median;
}
