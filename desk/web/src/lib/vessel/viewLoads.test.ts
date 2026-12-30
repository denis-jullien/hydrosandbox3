import { describe, expect, it, vi } from 'vitest';
vi.mock('$lib/ros/topics', () => ({ watchTopics: () => () => {} }));
import { loadsLattice, loadsMessage } from './testing/viewLoads';
import { validSample } from '$lib/sim/stripLoads';
import { loadsGeometry, partLoads, structuralSample } from './viewLoads';

const c = Math.cos(0.1), s = Math.sin(0.1);

describe('the loads of the plant on the lattice of the scene', () => {
    it('the strips of a part follow its quarter chord from the first station', () => {
        const { parts, strips } = loadsGeometry(loadsLattice(['foil', 'elevator_port']));
        expect(parts.map((p) => [p.name, p.frame, p.datum])).toEqual([['foil', 'foil_frame', [0, 0, 1]], ['elevator_port', 'elevator_port_frame', [-1, 0, 1]]]);
        expect(parts[1].centre.toArray()).toEqual([-1, 0.5, 1]);
        expect(strips.map((r) => [r.wing_link, r.panel_index, r.strip_index, r.s_start_m, r.s_end_m])).toEqual(
            [['foil', 0, 0, 0, 0.5], ['foil', 1, 1, 0.5, 1], ['elevator_port', 2, 0, 0, 0.5], ['elevator_port', 3, 1, 0.5, 1]]);
        expect(strips[3]).toMatchObject({ a_m: [0, 0.5, 0], b_m: [0, 1, 0], reference_m: [0, 0.75, 0] });
    });
    it('gives each part its load and its frame', () => {
        const [foil, elevator] = partLoads(loadsLattice(['foil', 'elevator_port']), loadsMessage(2, { force: (i) => [0, 0, -100 * (i + 1)] }));
        expect(foil).toMatchObject({ part: 'foil', frame: 'foil_frame' });
        expect(elevator.force.toArray()).toEqual([0, 0, -700]);          // the strips 2 and 3
        expect(elevator.torque.toArray()).toEqual([1, 2, 3]);
    });
    it('makes the sample of the recorder, with the frame of each part at the step', () => {
        const pose = [c, 0, s, 0, 1, 0, -s, 0, c, 0.2, 0, 0.3];          // a turn of 0.1 rad about y, and a shift
        const sample = structuralSample(loadsLattice(['foil']), loadsMessage(1, { force: (i) => [1, 2, i], pose, time: 3.25, epoch: 7 }))!;
        expect(validSample(sample)).toBe(true);
        expect(sample).toMatchObject({ epoch: '7', time_s: 3.25 });
        expect(sample.frames[0].datum_link_m).toEqual([0, 0, 1]);
        const origin = sample.frames[0].origin_body_m;
        [s + 0.2, 0, c + 0.3].forEach((v, i) => expect(origin[i]).toBeCloseTo(v, 12));
        expect(sample.strips.map((r) => [r.force_N, r.moment_at_reference_Nm])).toEqual([[[1, 2, 0], [1, 2, 3]], [[1, 2, 1], [1, 2, 3]]]);
    });
    it('gives nothing for step 0 and for the lattice of another craft', () => {
        const lattice = loadsLattice(['foil']), other = loadsMessage(2, {});
        const none = { ...other, part_pose: [], part_wrench: [], strip_wrench: [] };
        for (const m of [other, none]) {
            expect(partLoads(lattice, m)).toEqual([]);
            expect(structuralSample(lattice, m)).toBeNull();
        }
    });
});
