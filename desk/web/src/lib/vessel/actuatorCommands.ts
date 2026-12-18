// The actuators by thing: the command of `/fcs/actuators/command` (hs_interfaces/ActuatorCommand: one
// names / values list by CONTROL name, rad or rev/s) and the state of `/fcs/actuators/state`
// (hs_interfaces/ActuatorState: "<thing>.angle" rad, "<thing>.speed" rev/s), paired through the
// controls of `/fcs/scene` (SceneControl: control → thing, kind). A control can drive more than one
// thing; each thing gets the value of its control (the command map of the core has no sign and no
// ratio: CommandEntry, definition/craft.py).

import { derived, readable, type Readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { vesselScene } from './scene';

export const COMMAND_TOPIC = '/fcs/actuators/command';
export const STATE_TOPIC = '/fcs/actuators/state';

export type ControlKind = 'angle_rad' | 'shaft_speed_revps';
export interface SceneControlMsg { control: string; thing: string; kind: string }
export interface NamesValues { names: string[]; values: ArrayLike<number> }

/** One thing: its control and kind, its command and its state (NaN until heard). */
export interface ThingActuator { thing: string; control: string; kind: string; command: number; state: number }

/** The state name of a thing of a kind (hs_plant/convert.py: ".angle", ".speed"). */
const stateName = (thing: string, kind: string): string => `${thing}.${kind === 'shaft_speed_revps' ? 'speed' : 'angle'}`;

function byName(list: NamesValues | null): Map<string, number> {
    const out = new Map<string, number>();
    if (!list) return out;
    const n = Math.min(list.names.length, list.values.length);
    for (let i = 0; i < n; i++) out.set(list.names[i], list.values[i]);
    return out;
}

/** Each thing of the scene controls, in their order, with its command and its state. */
export function pairByThing(controls: readonly SceneControlMsg[], command: NamesValues | null, state: NamesValues | null): Map<string, ThingActuator> {
    const commands = byName(command);
    const states = byName(state);
    const out = new Map<string, ThingActuator>();
    for (const { control, thing, kind } of controls) {
        out.set(thing, {
            thing, control, kind,
            command: commands.get(control) ?? Number.NaN,
            state: states.get(stateName(thing, kind)) ?? Number.NaN,
        });
    }
    return out;
}

const latest = (topic: string): Readable<NamesValues | null> => readable<NamesValues | null>(null, (set) =>
    watchTopics((t) => t === topic, (_t, m: NamesValues) => set({ names: [...m.names], values: Array.from(m.values) })));

/** The actuators of the craft of `/fcs/scene` by thing (empty before the scene). */
export const actuators: Readable<Map<string, ThingActuator>> = derived(
    [vesselScene, latest(COMMAND_TOPIC), latest(STATE_TOPIC)],
    ([$scene, $command, $state]) => pairByThing($scene.vessel?.scene.controls ?? [], $command, $state),
);
