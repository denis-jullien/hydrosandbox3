// A /fcs/plant/ventilation message for tests (hs_interfaces/PlantVentilation): each unit is wet
// until a value says otherwise. One strip for each unit, in the order of the units.
import { fakeBridge } from '$lib/ros/testing/fakeBridge';
import { bridgeName, bridgeSchema } from '$lib/ros/testing/hsSchemas';
import type { Ventilation } from '../ventilation';

const TYPE = 'hs_interfaces/PlantVentilation';

export interface Unit {
    name: string; upper?: string; lower?: string; air?: number; reach?: number; byUser?: boolean; age?: number;
}

export function message(units: Unit[], more: Partial<Ventilation> = {}): Ventilation {
    return {
        stamp: { sec: 1, nanosec: 0 }, epoch: 0, on: true,
        units: units.map((u) => u.name),
        upper_side: units.map((u) => u.upper ?? 'up'),
        lower_side: units.map((u) => u.lower ?? 'down'),
        air: units.map((u) => u.air ?? 0),
        reach: units.map((u) => u.reach ?? 0),
        start_ratio: units.map(() => 0),
        stay_ratio: units.map(() => 0),
        path: units.map(() => ''),
        by_user: units.map((u) => u.byUser ?? false),
        air_age_s: units.map((u) => u.age ?? 0),
        strip_unit: units.map((_, i) => i),
        ...more,
    };
}

export function advertiseVentilation(): void {
    fakeBridge.advertise('/fcs/plant/ventilation', bridgeName(TYPE), bridgeSchema(TYPE));
}

export function sendVentilation(m: Ventilation): void {
    fakeBridge.publish('/fcs/plant/ventilation', m);
}
