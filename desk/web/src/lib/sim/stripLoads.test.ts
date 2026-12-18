import { describe, expect, it } from 'vitest';
import { StructuralRecorder, add, rotate, cross, structuralCsv, compactStructuralCsv, structuralFrameCsv, elevatorLinks, validSample, type StructuralSample, type Mat, type Vec } from './stripLoads';

const identity: Mat = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
const turn: Mat = [[0, -1, 0], [1, 0, 0], [0, 0, 1]];
export function sample(t = 1, z = [10, 20]): StructuralSample {
    return { schema: 'fcs.structural_loads.v1', epoch: '9007199254740993', time_s: t,
        frames: [{ wing_link: 'foil', frame_id: 'foil/quarter_chord_datum', datum_link_m: [0, 0, 0], origin_body_m: [10, 20, 30], rotation_to_body: identity }],
        strips: z.map((f, i) => ({ panel_index: i, strip_index: i, wing_link: 'foil', s_start_m: i/2, s_end_m: (i+1)/2,
            a_m: [0, i/2, 0], b_m: [0, (i+1)/2, 0], reference_m: [0, (i+0.5)/2, 0],
            valid: true, force_N: [3, 4, f], moment_at_reference_Nm: [1, 2, 3] })) };
}
function parseRow(line: string): string[] {
    const result: string[] = []; let token = '', quoted = false;
    for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '"') { if (quoted && line[i+1] === '"') { token += '"'; i++; } else quoted = !quoted; }
        else if (ch === ',' && !quoted) { result.push(token); token = ''; } else token += ch;
    }
    result.push(token); return result;
}
function csvRows(csv: string) {
    const lines = csv.trim().split('\r\n').map(parseRow);
    return { lines, data: lines.slice(3).map((row) => Object.fromEntries(lines[0].map((key, i) => [key, row[i]]))) };
}

describe('structural loads in CAD and vessel frames', () => {
    it('preserves a complete wrench through CAD origin and orientation edits', () => {
        const recorder = new StructuralRecorder();
        recorder.setCalibration('foil', { origin: [1, 0, 0], rpy: [0, 0, 90] });
        const wire = sample(); wire.frames[0].rotation_to_body = turn;
        expect(recorder.accept(wire)).toBe(true);
        const cad = recorder.wing.snapshot.rows[0], vessel = recorder.vessel.snapshot.rows[0];
        expect(cad.current[0]).toBeCloseTo(4);
        expect(cad.current[1]).toBeCloseTo(-3);
        expect(cad.current[4]).toBeCloseTo(2);
        expect(cad.current[5]).toBeCloseTo(-1);
        const physicalPoint = add(rotate(cad.frame.rotation, cad.reference), cad.frame.origin);
        physicalPoint.forEach((v, i) => expect(v).toBeCloseTo(vessel.reference[i]));
        const fBody = rotate(cad.frame.rotation, cad.current.slice(0, 3) as Vec);
        const mBody = add(rotate(cad.frame.rotation, cad.current.slice(4, 7) as Vec), cross(physicalPoint, fBody));
        const expected = add(vessel.current.slice(4, 7) as Vec, cross(vessel.reference, vessel.current.slice(0, 3) as Vec));
        mBody.forEach((v, i) => expect(v).toBeCloseTo(expected[i]));
    });
    it('computes extrema in each frame from every sample, rather than rotating an envelope', () => {
        const recorder = new StructuralRecorder();
        const a = sample(1), b = sample(2);
        b.frames[0].rotation_to_body = turn;
        recorder.accept(a); recorder.accept(b);
        expect(recorder.wing.snapshot.rows[0].min[0]).toBe(3);
        expect(recorder.vessel.snapshot.rows[0].min[0]).toBe(-4);
        expect(recorder.vessel.snapshot.rows[0].max[0]).toBe(3);
    });
    it('retains the simultaneous distribution at a peak, not independent strip maxima', () => {
        const recorder = new StructuralRecorder();
        recorder.accept(sample(1, [10, 100]));
        recorder.accept(sample(2, [500, -20]));
        recorder.accept(sample(3, [1, 200]));
        const entry = recorder.wing.cases().find((c) => c.criteria.includes('foil/strip_0/Fz/max'))!;
        expect(entry.snapshot.last).toBe(2);
        expect(entry.snapshot.rows.map((r) => r.current[2])).toEqual([500, -20]);
        const cases = csvRows(structuralCsv(recorder.wing, 'cases')).data;
        expect(cases.filter((r) => r.case_id === entry.id).map((r) => Number(r.Fz_current_N))).toEqual([500, -20]);
    });
    it('includes other wings at the same instant when one wing triggers a critical case', () => {
        const recorder = new StructuralRecorder();
        for (const [t, z] of [[1, 10], [2, 500], [3, 20]]) {
            const wire = sample(t, [z, 100-t]);
            wire.frames.push({ ...wire.frames[0], wing_link: 'tail', frame_id: 'tail/default' });
            wire.strips[1].wing_link = 'tail'; wire.strips[1].strip_index = 0;
            recorder.accept(wire);
        }
        const critical = recorder.wing.cases().find((c) => c.criteria.includes('foil/strip_0/Fz/max'))!;
        expect(critical.snapshot.rows.map((r) => r.link)).toEqual(['foil', 'tail']);
        expect(critical.snapshot.rows.map((r) => r.current[2])).toEqual([500, 98]);
        expect(critical.criteria.some((c) => c.includes('total_about_frame_origin'))).toBe(true);
    });
    it('documents EVERY CSV column with aligned description and unit rows, and labels data rows', () => {
        const recorder = new StructuralRecorder(); recorder.accept(sample(1, [-12, 100])); recorder.accept(sample(2, [10, 0]));
        for (const kind of ['envelope', 'cases'] as const) {
            const { lines, data } = csvRows(structuralCsv(recorder.wing, kind));
            expect(lines[1][0]).toBe('column_description');
            expect(lines[2][0]).toBe('column_unit');
            expect(lines[1].slice(1).every((v) => v.length > 0)).toBe(true);
            expect(lines.every((row) => row.length === lines[0].length)).toBe(true);
            expect(new Set(lines[0]).size).toBe(lines[0].length);
            expect(data.every((r) => r.record_type === 'data')).toBe(true);
            expect(data[0].epoch).toBe('9007199254740993');
            expect(data[0].reference_y_m).toBe('0.25');
            expect(data[0].Mx_at_reference_current_Nm).toBe('1');
        }
        const envelope = csvRows(structuralCsv(recorder.wing, 'envelope')).data;
        expect(envelope[0].Fz_min_N_per_m).toBe('-24');
        expect(envelope[0].Fz_max_time_s).toBe('2');
    });
    it('rejects incomplete/nonfinite cases, malformed rotations and repeated timestamps', () => {
        const recorder = new StructuralRecorder();
        const bad = sample(); bad.strips[0].valid = false;
        expect(recorder.accept(bad)).toBe(false);
        const improper = sample(); improper.frames[0].rotation_to_body = [[1, 0, 0], [0, 1, 0], [0, 0, -1]];
        expect(validSample(improper)).toBe(false);
        const nonfinite = sample(); nonfinite.strips[0].force_N[0] = NaN;
        expect(recorder.accept(nonfinite)).toBe(false);
        expect(recorder.accept(sample())).toBe(true);
        expect(recorder.accept(sample())).toBe(false);
        expect(recorder.wing.snapshot.count).toBe(1);
    });
    it('restarts recording after epoch, geometry and calibration changes', () => {
        const recorder = new StructuralRecorder(); recorder.accept(sample(10, [100, 200]));
        const next = sample(0, [2, 3]); next.epoch = 'new'; recorder.accept(next);
        expect(recorder.wing.snapshot.rows[0].max[2]).toBe(2);
        expect(recorder.wing.snapshot.count).toBe(1);
        expect(recorder.setCalibration('foil', { origin: [0, 0, 0], rpy: [0, 0, 90] })).toBe(true);
        expect(recorder.wing.cases()).toHaveLength(1);
        expect(recorder.wing.snapshot.count).toBe(1);
        expect(recorder.wing.snapshot.rows[0].current[0]).toBeCloseTo(4);
        expect(recorder.setCalibration('foil', { origin: [NaN, 0, 0], rpy: [0, 0, 0] })).toBe(false);
        next.time_s = 1; next.strips[0].a_m = [0, -0.1, 0]; recorder.accept(next);
        next.time_s = 2; next.strips[0].a_m = [0, -0.2, 0]; recorder.accept(next);
        expect(recorder.wing.snapshot.count).toBe(1);
    });
});

describe('compact elevator exports', () => {
    function recorded() {
        const recorder = new StructuralRecorder();
        const names = ['main', 'elevator_C', 'elevator_P', 'elevator_S'];
        for (const [t, main, elevator] of [[1, 0, 10], [2, 1000, 15], [3, 0, 20]]) {
            const wire = sample(t, [main, elevator, elevator/2, elevator/5]);
            wire.frames = names.map((wing_link) => ({ ...wire.frames[0], wing_link, frame_id: `${wing_link}/default` }));
            wire.strips.forEach((r, i) => { r.wing_link = names[i]; r.strip_index = 0; });
            recorder.accept(wire);
        }
        return { recorder, links: elevatorLinks(names) };
    }
    it('keeps all elevator parts and excludes events critical only to main/mast', () => {
        const { recorder, links } = recorded();
        expect(links).toEqual(['elevator_C', 'elevator_P', 'elevator_S']);
        const { lines, data } = csvRows(compactStructuralCsv(recorder.wing, 'cases', links));
        expect(lines[0]).toEqual(['record_type', 'case_id', 'time_s', 'surface', 'frame_id', 'strip', 's_m', 'x_m', 'y_m', 'z_m', 'Fx_N', 'Fy_N', 'Fz_N', 'Mx_Nm', 'My_Nm', 'Mz_Nm']);
        expect(data).toHaveLength(6);
        expect(new Set(data.map((r) => r.time_s))).toEqual(new Set(['1', '3']));
        expect(data.every((r) => links.includes(r.surface))).toBe(true);
        expect(lines.every((r) => r.length === 16)).toBe(true);
        expect(lines[1].slice(1).every(Boolean)).toBe(true);
    });
    it('exports frame details once per surface and case, with matching IDs and filtered criteria', () => {
        const { recorder, links } = recorded();
        const frames = csvRows(structuralFrameCsv(recorder.wing, 'cases', links));
        const loads = csvRows(compactStructuralCsv(recorder.wing, 'cases', links)).data;
        expect(frames.data).toHaveLength(6);
        expect(frames.lines[0]).toContain('frame_to_body_R11');
        expect(new Set(frames.data.map((r) => `${r.case_id}/${r.wing_link}`))).toEqual(new Set(loads.map((r) => `${r.case_id}/${r.surface}`)));
        expect(frames.data.every((r) => !r.critical_criteria.includes('main/'))).toBe(true);
        expect(csvRows(structuralCsv(recorder.wing, 'cases', links)).data).toHaveLength(6);
    });
    it('exports the displayed envelope component in twelve columns with the correct unit', () => {
        const { recorder, links } = recorded();
        const { lines, data } = csvRows(compactStructuralCsv(recorder.wing, 'envelope', links, 2, true));
        expect(lines[0]).toHaveLength(12);
        expect(data).toHaveLength(3);
        expect(data[0].component).toBe('Fz'); expect(data[0].unit).toBe('N/m');
        expect(Number(data[0].min)).toBe(20); expect(Number(data[0].max)).toBe(40);
        const moment = csvRows(compactStructuralCsv(recorder.wing, 'envelope', links, 4, true)).data;
        expect(moment[0].unit).toBe('Nm');
    });
});
