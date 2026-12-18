// Water types: per-channel attenuation σ (m⁻¹, absorption + scattering; Jerlov / Pope & Fry
// orders of magnitude, tuned so foils 0.3–1 m deep read at visibility 1) and the body (in-scatter)
// albedo seen where no geometry is behind the water.
import type { LocationPreset } from '$lib/sim/stores/location';
import type { WaterTypeChoice } from '$lib/sim/stores/waterEffects';

export type WaterTypeId = 'ocean' | 'coastal' | 'lake';
type RGB = [number, number, number];
export const WATER_TYPES: Record<WaterTypeId, { sigma: RGB; body: RGB }> = {
    ocean:   { sigma: [0.45, 0.07, 0.035], body: [0.004, 0.028, 0.072] },   // Jerlov I–II: deep blue
    coastal: { sigma: [0.60, 0.26, 0.30],  body: [0.018, 0.060, 0.052] },   // Jerlov 3C: green-blue
    lake:    { sigma: [0.50, 0.14, 0.18],  body: [0.010, 0.050, 0.056] },   // alpine lake: cyan-green
};
const AUTO: Record<LocationPreset | 'custom', WaterTypeId> = {
    'lake-geneva': 'lake', mediterranean: 'ocean', 'north-sea': 'coastal', 'valencia-harbour': 'coastal', custom: 'ocean',
};

export function resolveWaterType(choice: WaterTypeChoice, preset: LocationPreset | 'custom'): WaterTypeId {
    return choice === 'auto' ? AUTO[preset] : choice;
}

export function effectiveSigma(id: WaterTypeId, visibility: number): RGB {
    return WATER_TYPES[id].sigma.map((s) => s / visibility) as RGB;
}
