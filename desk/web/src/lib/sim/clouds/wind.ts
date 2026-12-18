// Cloud drift direction: the sea's propagation direction when a sea is set (a wind sea travels
// with the wind), else a fixed default. NED degrees → three space (x = E, z = −N).

export const DEFAULT_WIND_DIR_DEG = 60;
export const CLOUD_DRIFT_MPS = 15;

export function windDirection(sea: { model: string; directionDeg: number }): [number, number, number] {
    const deg = sea.model !== 'none' && Number.isFinite(sea.directionDeg) ? sea.directionDeg : DEFAULT_WIND_DIR_DEG;
    const r = (deg * Math.PI) / 180;
    return [Math.sin(r), 0, -Math.cos(r)];
}
