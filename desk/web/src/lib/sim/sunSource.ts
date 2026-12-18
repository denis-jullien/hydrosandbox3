// Effective sun (and moon) for the scene: the manual sliders, or the real sun/moon at the
// location for the chosen instant (astronomy-engine; azimuth from north, clockwise).

import { Body, Equator, Horizon, Observer } from 'astronomy-engine';
import type { EnvironmentState } from './stores/environment';
import type { LocationState } from './stores/location';

export interface SunState {
    elevationDeg: number;
    azimuthDeg: number;
    moon: { elevationDeg: number; azimuthDeg: number } | null;
    date: Date | null;
}

function horizontal(body: Body, date: Date, observer: Observer) {
    const eq = Equator(body, date, observer, true, true);
    const h = Horizon(date, observer, eq.ra, eq.dec, 'normal');
    return { elevationDeg: h.altitude, azimuthDeg: h.azimuth };
}

export function sunFromEnvironment(env: EnvironmentState, loc: LocationState, now: Date): SunState {
    if (env.sunMode !== 'realtime') {
        return { elevationDeg: env.sunElevationDeg, azimuthDeg: env.sunAzimuthDeg, moon: null, date: null };
    }
    const parsed = env.realtimeOverride ? new Date(env.realtimeOverride) : null;
    const date = parsed && !Number.isNaN(parsed.getTime()) ? parsed : now;
    const observer = new Observer(loc.latitudeDeg, loc.longitudeDeg, loc.altitudeM);
    const sun = horizontal(Body.Sun, date, observer);
    return { ...sun, moon: horizontal(Body.Moon, date, observer), date };
}
