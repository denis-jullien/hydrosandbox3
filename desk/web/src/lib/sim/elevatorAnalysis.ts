/** Stable, display-independent input for structural analysis and a reproducible Quarto report. */
import { elevatorLinks, COMPONENT_KEYS, type FrameEnvelope, type StripRow, type StripSnapshot } from './stripLoads';

export interface AnalysisFile { name: string; text: string }
interface Field<T> { name: string; unit: string; description: string; read: (row: T) => string | number }
const field = <T>(name: string, unit: string, description: string, read: (row: T) => string | number): Field<T> => ({ name, unit, description, read });
const cell = (v: string | number) => typeof v === 'number' ? Number.isFinite(v) ? String(v) : '' : `"${v.replaceAll('"', '""')}"`;
const csv = <T>(fields: Field<T>[], rows: T[]) => [fields.map((f) => f.name), ...rows.map((r) => fields.map((f) => f.read(r)))]
    .map((r) => r.map(cell).join(',')).join('\r\n')+'\r\n';
export const ELEVATOR_ANALYSIS_SCHEMA = 'fcs.elevator_analysis.v1';
/** The elevator parts of the crafts, port to starboard (the part names of `vessels/`). */
const ELEVATORS: Record<string, string> = {
    elevator_port: 'Port', elevator_panel_p: 'Port', elevator: 'Elevator', elevator_centre: 'Centre',
    elevator_stbd: 'Starboard', elevator_panel_s: 'Starboard',
};
const ELEVATOR_ORDER = Object.keys(ELEVATORS);
export const elevatorLabel = (link: string): string => ELEVATORS[link] ?? link;
export function elevatorRows(snapshot: StripSnapshot): { link: string; label: string; rows: StripRow[] }[] {
    const links = elevatorLinks([...new Set(snapshot.rows.map((r) => r.link))]);
    const rank = (name: string) => ELEVATOR_ORDER.includes(name) ? ELEVATOR_ORDER.indexOf(name) : ELEVATOR_ORDER.length;
    return links.sort((a, b) => rank(a)-rank(b) || a.localeCompare(b)).map((link) => ({ link, label: elevatorLabel(link),
        rows: snapshot.rows.filter((r) => r.link === link).sort((a, b) => a.start-b.start) }));
}

/** Always CAD-frame loads in SI, every component, every elevator part, all final critical cases + latest. */
export function elevatorAnalysisFiles(envelope: FrameEnvelope, rejectedSamples = 0): AnalysisFile[] {
    const latest = envelope.snapshot;
    const groups = elevatorRows(latest), links = new Set(groups.map((g) => g.link));
    if (!links.size || latest.last === null) throw new Error('No elevator samples available.');
    const geometry = groups.flatMap((g) => g.rows);
    if (geometry.some((r) => !r.frame.id.endsWith('/CAD'))) throw new Error('Elevator analysis requires wing/CAD-frame data.');
    const retained = envelope.cases().map((c) => ({ ...c, criteria: c.criteria.filter((k) => links.has(k.split('/')[0])) }))
        .filter((c) => c.criteria.length);
    const latestId = `${latest.epoch}:${latest.last}`;
    if (!retained.some((c) => c.id === latestId)) retained.push({ id: latestId, criteria: [], snapshot: latest });
    retained.sort((a, b) => a.snapshot.last!-b.snapshot.last!);
    const cases = retained.map((c, i) => ({ ...c, shortId: `C${String(i+1).padStart(3, '0')}`, isLatest: c.id === latestId }));
    const samples = cases.flatMap((c) => {
        const rows = c.snapshot.rows.filter((r) => links.has(r.link));
        if (rows.length !== geometry.length || geometry.some((r) => !rows.some((v) => v.id === r.id)))
            throw new Error('An elevator case is incomplete; recording must be reset.');
        return rows.map((row) => ({ row, caseId: c.shortId }));
    });
    const frames = cases.flatMap((c) => groups.map((g) => ({ caseId: c.shortId, row: c.snapshot.rows.find((r) => r.link === g.link)! })));
    const definitions: { file: string; column: string; unit: string; description: string }[] = [];
    const file = <T>(name: string, fields: Field<T>[], rows: T[]): AnalysisFile => {
        definitions.push(...fields.map((f) => ({ file: name, column: f.name, unit: f.unit, description: f.description })));
        return { name, text: csv(fields, rows) };
    };
    type Case = typeof cases[number]; type Sample = typeof samples[number]; type Frame = typeof frames[number];
    const files: AnalysisFile[] = [];
    files.push(file<Case>('cases.csv', [
        field('case_id', '', 'Short case identifier. All surfaces with this ID are simultaneous.', (c) => c.shortId),
        field('time_s', 's', 'Simulation time of this complete simultaneous load case.', (c) => c.snapshot.last!),
        field('source_case_id', '', 'Original epoch:simulation-time identifier; preserve as text.', (c) => c.id),
        field('is_latest', '', '1 if this is the latest accepted telemetry sample at export.', (c) => Number(c.isLatest)),
        field('critical_criteria', '', 'Semicolon-separated final strip/section extrema selecting this case. Section moments are about the CAD datum, not necessarily the attachment.', (c) => c.criteria.join(';')),
    ], cases));
    const geometryFields: Field<StripRow>[] = [
        field('surface', '', 'Elevator surface link. Join geometry and loads by surface + strip.', (r) => r.link),
        field('frame_id', '', 'Wing-fixed CAD coordinate system used for geometry and vector components.', (r) => r.frame.id),
        field('strip', '', 'Zero-based index within the surface.', (r) => r.strip),
        field('panel_index', '', 'Global fixed build-strip index in the simulator.', (r) => r.id),
        field('s_start_m', 'm', 'Quarter-chord arc start from this surface first definition station, not necessarily its root.', (r) => r.start),
        field('s_end_m', 'm', 'Quarter-chord arc end.', (r) => r.end),
        field('width_m', 'm', 'Actual fixed strip arc width. Divide forces by this to obtain N/m.', (r) => r.end-r.start),
    ];
    for (const key of ['a', 'b', 'reference'] as const) for (let i = 0; i < 3; i++) geometryFields.push(field(
        `${key}_${'xyz'[i]}_m`, 'm', key === 'reference' ? 'Wrench reference point in frame_id. Apply force here AND the residual moment; not a reconstructed centre of pressure.' : `Fixed quarter-chord endpoint ${key} in frame_id.`, (r) => r[key][i]));
    files.push(file('geometry.csv', geometryFields, geometry));
    const loadFields: Field<Sample>[] = [
        field('case_id', '', 'Join to cases.csv for time and event criteria, and frames.csv for transforms.', (s) => s.caseId),
        field('surface', '', 'Join to geometry.csv by surface + strip.', (s) => s.row.link),
        field('strip', '', 'Zero-based index within the surface.', (s) => s.row.strip),
    ];
    for (let i = 0; i < 3; i++) loadFields.push(field(`F${'xyz'[i]}_N`, 'N', 'Integrated strip force component in its wing/CAD frame; apply at geometry.reference_x/y/z_m.', (s) => s.row.current[i]));
    for (let i = 0; i < 3; i++) loadFields.push(field(`M${'xyz'[i]}_Nm`, 'N*m', 'Moment about geometry.reference_x/y/z_m in the same frame; apply WITH the force.', (s) => s.row.current[4+i]));
    files.push(file('loads.csv', loadFields, samples));
    const frameFields: Field<Frame>[] = [
        field('case_id', '', 'Join to cases.csv. Transform is evaluated at this sample time.', (f) => f.caseId),
        field('surface', '', 'Surface whose local CAD frame this transform describes.', (f) => f.row.link),
        field('frame_id', '', 'Wing-fixed CAD frame. Body frame is base_link_fsd.', (f) => f.row.frame.id),
    ];
    for (let i = 0; i < 3; i++) frameFields.push(field(`origin_body_${'xyz'[i]}_m`, 'm', 'CAD frame origin in body FSD at this case time.', (f) => f.row.frame.origin[i]));
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) frameFields.push(field(`R${i+1}${j+1}`, '', 'Row-major CAD-to-body rotation: p_body=R*p_CAD+origin_body; F_body=R*F_CAD. A moment about the same physical reference point rotates only.', (f) => f.row.frame.rotation[i][j]));
    for (let i = 0; i < 3; i++) frameFields.push(field(`cad_origin_default_${'xyz'[i]}_m`, 'm', 'CAD datum origin in the default first-quarter-chord-station wing frame.', (f) => f.row.frame.calibration.origin[i]));
    for (let i = 0; i < 3; i++) frameFields.push(field(`cad_${['roll', 'pitch', 'yaw'][i]}_deg`, 'deg', 'CAD axes relative to the default wing frame: Rz(yaw)*Ry(pitch)*Rx(roll), degrees.', (f) => f.row.frame.calibration.rpy[i]));
    files.push(file('frames.csv', frameFields, frames));
    const extrema = geometry.flatMap((row) => COMPONENT_KEYS.map((component, index) => ({ row, component, index })));
    type Extreme = typeof extrema[number];
    files.push(file<Extreme>('envelope.csv', [
        field('surface', '', 'Join to geometry.csv by surface + strip.', (e) => e.row.link),
        field('strip', '', 'Zero-based strip within this surface.', (e) => e.row.strip),
        field('component', '', 'Fx/Fy/Fz/Fmag or Mx/My/Mz/Mmag. Moments are residual couples about geometry.reference, not internal bending loads.', (e) => e.component),
        field('unit', '', 'N for integrated force; N*m for reference-point moment. Use geometry.width_m to calculate force per metre.', (e) => e.index<4 ? 'N' : 'N*m'),
        field('current', '', 'Value at metadata.recording.last_time_s.', (e) => e.row.current[e.index]),
        field('min', '', 'Lowest signed value in this CAD frame. Different extrema need not be simultaneous.', (e) => e.row.min[e.index]),
        field('min_time_s', 's', 'Simulation time of the minimum.', (e) => e.row.minTime[e.index]),
        field('max', '', 'Highest signed value in this CAD frame. Use loads.csv cases for simultaneous distributions.', (e) => e.row.max[e.index]),
        field('max_time_s', 's', 'Simulation time of the maximum.', (e) => e.row.maxTime[e.index]),
    ], extrema));
    files.push({ name: 'metadata.json', text: JSON.stringify({ schema: ELEVATOR_ANALYSIS_SCHEMA,
        frame: 'wing_CAD', body_frame: 'base_link_fsd', units: { length: 'm', force: 'N', moment: 'N*m', time: 's', angle: 'deg' },
        surfaces: groups.map((g) => ({ link: g.link, label: g.label, strips: g.rows.length })),
        recording: { epoch: latest.epoch, first_time_s: latest.first, last_time_s: latest.last, accepted_samples: latest.count, rejected_samples: rejectedSamples },
        case_count: cases.length, strip_count: geometry.length,
        load_scope: 'Sampled lattice loads and section drag of each strip.',
        exclusions: ['buoyancy', 'weight and structural inertia', 'junction drag', 'strut drag at the waterline'],
        limitations: ['Normally 20 Hz telemetry; faster peaks may be missed.', 'Recording covers only samples observed by the viewer since connection/reset/calibration change.',
            'One load for each strip; no pressure over the chord.', 'CAD datum is not automatically an attachment/root.', 'No material, stress, buckling, fatigue or design-factor assessment.'],
    }, null, 2)+'\n' });
    files.push({ name: 'README.txt', text: `Elevator analysis archive — ${ELEVATOR_ANALYSIS_SCHEMA}

This is the fixed input for analysis and a future Quarto team report. All CSV files
have ONE header row followed by data. Column descriptions and units are in columns.csv.
All numeric load/geometry values retain full precision. The chart component does not
affect this archive. Frames are always wing-fixed CAD frames, units always SI.

cases.csv     One simultaneous instant per case_id; final elevator extrema + latest.
geometry.csv  One row per surface/strip: bounds, reference point, real width and frame.
loads.csv     One row per case/surface/strip: Fx/Fy/Fz and Mx/My/Mz at that reference.
frames.csv    One row per case/surface: CAD-to-body transform and datum settings.
envelope.csv  One row per surface/strip/component: signed min/max, times and current.
metadata.json Schema version, recording interval, run ID, sample counts and limitations.
columns.csv   Definition and unit of every CSV column.

JOIN loads to cases on case_id; join geometry on surface + strip; join frames on
case_id + surface. All loads with one case_id belong together. Never combine the
independent maxima into an invented simultaneous load case.

Apply each strip force at geometry.reference_x/y/z_m WITH its residual moment.
Force per metre = force / geometry.width_m. Point transform: p_body = R*p_CAD+o.
F_body=R*F_CAD. A moment about the same physical reference point rotates only.
Moment about another origin adds the force lever arm: M_origin=M_reference+p×F.
For an assembly resultant transform every section into the same frame/reference.

The default datum is the first quarter-chord station, not necessarily the attachment.
This is a sampled export of the strip loads, not a complete structural design load case.
Read metadata.json for excluded loads and recording limits before material sizing.
` });
    definitions.push(...[
        { file: 'columns.csv', column: 'file', unit: '', description: 'CSV file name.' },
        { file: 'columns.csv', column: 'column', unit: '', description: 'Column name.' },
        { file: 'columns.csv', column: 'unit', unit: '', description: 'Physical unit; blank for identifiers or values whose component/unit is specified in the same row.' },
        { file: 'columns.csv', column: 'description', unit: '', description: 'Column definition.' },
    ]);
    files.push({ name: 'columns.csv', text: csv([
        field('file', '', 'CSV file name.', (r: typeof definitions[number]) => r.file),
        field('column', '', 'Column name.', (r: typeof definitions[number]) => r.column),
        field('unit', '', 'Physical unit; blank for identifiers or values whose component/unit is specified in the same row.', (r: typeof definitions[number]) => r.unit),
        field('description', '', 'Column definition.', (r: typeof definitions[number]) => r.description),
    ], definitions) });
    return files;
}

/** Standard ZIP STORE archive: UTF-8 text, deterministic headers, no dependencies. */
export function zipTextFiles(files: AnalysisFile[]): Uint8Array<ArrayBuffer> {
    const encoder = new TextEncoder();
    const table = Array.from({ length: 256 }, (_, i) => { let c=i; for (let b=0;b<8;b++) c=c&1 ? 0xedb88320^(c>>>1) : c>>>1; return c>>>0; });
    const entries = files.map((f) => {
        const name=encoder.encode(f.name), data=encoder.encode(f.text);
        let crc=0xffffffff; for (const b of data) crc=table[(crc^b)&255]^(crc>>>8);
        return { name, data, crc:(crc^0xffffffff)>>>0, offset:0 };
    });
    const localSize=entries.reduce((n,e)=>n+30+e.name.length+e.data.length,0);
    const centralSize=entries.reduce((n,e)=>n+46+e.name.length,0);
    const bytes=new Uint8Array(localSize+centralSize+22), view=new DataView(bytes.buffer);
    const u16=(o:number,v:number)=>view.setUint16(o,v,true),u32=(o:number,v:number)=>view.setUint32(o,v,true);
    let pos=0;
    for(const e of entries){e.offset=pos;u32(pos,0x04034b50);u16(pos+4,20);u16(pos+6,0x800);u16(pos+12,33);u32(pos+14,e.crc);u32(pos+18,e.data.length);u32(pos+22,e.data.length);u16(pos+26,e.name.length);bytes.set(e.name,pos+30);bytes.set(e.data,pos+30+e.name.length);pos+=30+e.name.length+e.data.length;}
    for(const e of entries){u32(pos,0x02014b50);u16(pos+4,20);u16(pos+6,20);u16(pos+8,0x800);u16(pos+14,33);u32(pos+16,e.crc);u32(pos+20,e.data.length);u32(pos+24,e.data.length);u16(pos+28,e.name.length);u32(pos+42,e.offset);bytes.set(e.name,pos+46);pos+=46+e.name.length;}
    u32(pos,0x06054b50);u16(pos+8,entries.length);u16(pos+10,entries.length);u32(pos+12,centralSize);u32(pos+16,localSize);
    return bytes;
}
