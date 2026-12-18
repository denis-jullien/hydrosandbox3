import { describe, expect, it } from 'vitest';
import { StructuralRecorder, type StructuralSample } from './stripLoads';
import { elevatorAnalysisFiles, elevatorRows, zipTextFiles, ELEVATOR_ANALYSIS_SCHEMA } from './elevatorAnalysis';

function wire(t: number, main: number, z: number): StructuralSample {
    const names = ['main', 'elevator_C', 'elevator_P', 'elevator_S'];
    return { schema: 'fcs.structural_loads.v1', epoch: '9007199254740993', time_s: t,
        frames: names.map((wing_link) => ({ wing_link, frame_id: `${wing_link}/default`, datum_link_m: [0, 0, 0], origin_body_m: [1, 2, 3], rotation_to_body: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] })),
        strips: names.map((wing_link, i) => ({ panel_index: i, strip_index: 0, wing_link, s_start_m: 0, s_end_m: 0.2,
            a_m: [0, 0, 0], b_m: [0, 0.2, 0], reference_m: [0, 0.1, 0], valid: true,
            force_N: [1, 2, i === 0 ? main : z], moment_at_reference_Nm: [3, 4, 5] })) };
}
function recorded() { const r = new StructuralRecorder(); r.accept(wire(1, 0, 10)); r.accept(wire(2, 1000, 15)); r.accept(wire(3, 0, 20)); r.accept(wire(4, 0, 17)); return r; }
function parse(text: string) {
    const rows = text.trim().split('\r\n').map((line) => {
        const cells: string[] = []; let value = '', quoted = false;
        for (let i=0;i<line.length;i++) { const c=line[i]; if(c==='"'){if(quoted&&line[i+1]==='"'){value+='"';i++;}else quoted=!quoted;}else if(c===','&&!quoted){cells.push(value);value='';}else value+=c; }
        cells.push(value); return cells;
    });
    return { header: rows[0], rows: rows.slice(1).map((r) => Object.fromEntries(rows[0].map((key, i) => [key, r[i]]))) };
}

describe('fixed elevator analysis archive', () => {
    it('exports a stable schema with all elevator parts/components, real widths and simultaneous joins', () => {
        const recorder = recorded(), files = elevatorAnalysisFiles(recorder.wing, 2);
        const byName = new Map(files.map((f) => [f.name, f.text]));
        expect([...byName.keys()].sort()).toEqual(['README.txt', 'cases.csv', 'columns.csv', 'envelope.csv', 'frames.csv', 'geometry.csv', 'loads.csv', 'metadata.json'].sort());
        const metadata = JSON.parse(byName.get('metadata.json')!);
        expect(metadata.schema).toBe(ELEVATOR_ANALYSIS_SCHEMA);
        expect(metadata.recording.epoch).toBe('9007199254740993');
        expect(metadata.recording.rejected_samples).toBe(2);
        const cases = parse(byName.get('cases.csv')!).rows;
        expect(cases.map((c) => c.time_s)).toEqual(['1', '3', '4']);
        expect(cases[2].is_latest).toBe('1');
        const geometry = parse(byName.get('geometry.csv')!).rows;
        expect(geometry.map((r) => r.surface)).toEqual(['elevator_P', 'elevator_C', 'elevator_S']);
        expect(geometry.every((r) => r.width_m === '0.2' && r.reference_y_m === '0.1')).toBe(true);
        const loads = parse(byName.get('loads.csv')!);
        expect(loads.header).toEqual(['case_id', 'surface', 'strip', 'Fx_N', 'Fy_N', 'Fz_N', 'Mx_Nm', 'My_Nm', 'Mz_Nm']);
        expect(loads.rows).toHaveLength(9);
        for (const c of cases) expect(loads.rows.filter((r) => r.case_id === c.case_id)).toHaveLength(3);
        expect(loads.rows.every((r) => Number(r.Mx_Nm)===3 && Number(r.My_Nm)===4 && Number(r.Mz_Nm)===5)).toBe(true);
        expect(parse(byName.get('frames.csv')!).rows).toHaveLength(9);
        expect(parse(byName.get('envelope.csv')!).rows).toHaveLength(24);
    });
    it('describes every CSV column, uses a single header row, and preserves complete float values', () => {
        const files = elevatorAnalysisFiles(recorded().wing);
        const definitions = parse(files.find((f) => f.name === 'columns.csv')!.text).rows;
        for (const f of files.filter((f) => f.name.endsWith('.csv'))) for (const column of parse(f.text).header)
            expect(definitions.some((d) => d.file===f.name && d.column===column && d.description.length>0)).toBe(true);
        expect(parse(files.find((f) => f.name === 'loads.csv')!.text).rows[0].Fx_N).toBe('1');
        expect(files.every((f) => !f.text.includes('column_description'))).toBe(true);
    });
    it('keeps ZIP bytes deterministic and supports UTF-8 with standard signatures and CRC32', () => {
        const files = [{ name: 'data.txt', text: '123456789' }, { name: 'notes.txt', text: 'N·m — centre' }];
        const zip = zipTextFiles(files), view = new DataView(zip.buffer);
        expect(view.getUint32(0, true)).toBe(0x04034b50);
        expect(view.getUint32(14, true)).toBe(0xcbf43926);
        expect(view.getUint32(zip.length-22, true)).toBe(0x06054b50);
        expect(view.getUint16(zip.length-12, true)).toBe(2);
        expect(zipTextFiles(files)).toEqual(zip);
        const n=view.getUint16(26,true), size=view.getUint32(18,true);
        expect(new TextDecoder().decode(zip.slice(30+n,30+n+size))).toBe('123456789');
    });
    it('orders the three panels and rejects a vessel-frame or empty analysis export', () => {
        const r=recorded(); expect(elevatorRows(r.wing.snapshot).map((p) => p.label)).toEqual(['Port','Centre','Starboard']);
        expect(() => elevatorAnalysisFiles(r.vessel)).toThrow('wing/CAD');
        expect(() => elevatorAnalysisFiles(new StructuralRecorder().wing)).toThrow('No elevator');
    });
});
