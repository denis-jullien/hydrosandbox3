import { get } from 'svelte/store';
import { describe, expect, it, vi } from 'vitest';
const ros = vi.hoisted(() => ({ send: null as any, stopped: 0 }));
vi.mock('$lib/ros/topics', () => ({ watchTopics: (_m: any, fn: any) => { ros.send = fn; return () => { ros.stopped++; }; } }));
import { hingeLoads, hingeLoadsOf, HINGES_TOPIC } from './hingeLoads';

const message = (epoch: number, load: number[], lattice: number[]) => ({ epoch, names: ['rake', 'flap', 'panel'], load_nm: load, lattice_nm: lattice });

describe('the hinge loads', () => {
    it('are by name; a panel has the value of the lattice only', () => {
        const loads = hingeLoadsOf(message(1, [5, -2, NaN], [NaN, -1.8, 0.3]), new Map());
        expect(loads.get('rake')).toEqual({ load: 5, latticeOnly: false, lattice: NaN, peak: 5 });
        expect(loads.get('flap')).toEqual({ load: -2, latticeOnly: false, lattice: -1.8, peak: -2 });
        expect(loads.get('panel')).toEqual({ load: 0.3, latticeOnly: true, lattice: 0.3, peak: 0.3 });
    });
    it('keep the largest size with its sign, until a reset of the plant', () => {
        let last: ReadonlyMap<string, { peak: number; load: number }> = new Map();
        const stop = hingeLoads.subscribe((v) => { last = v; });
        const send = (epoch: number, load: number) => ros.send(HINGES_TOPIC, message(epoch, [load, load, NaN], [NaN, 0, load]));
        for (const load of [3, -7, NaN, 4]) send(1, load);
        for (const name of ['rake', 'flap', 'panel']) expect(last.get(name)).toMatchObject({ load: 4, peak: -7 });
        send(2, 1);
        expect(last.get('rake')).toMatchObject({ load: 1, peak: 1 });
        stop();
        expect(ros.stopped).toBe(1);                      // no pane, no reader: the plant sends nothing
        expect(get(hingeLoads).size).toBe(0);
    });
});
