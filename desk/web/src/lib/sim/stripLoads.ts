/** Structural snapshots: forces AND residual couples, with explicit points and frames. */
export type Vec = [number, number, number];
export type Mat = [Vec, Vec, Vec];
export type LoadFrame = 'wing' | 'vessel';
export interface Calibration { origin: Vec; rpy: Vec }
export const DEFAULT_CALIBRATION: Calibration = { origin: [0, 0, 0], rpy: [0, 0, 0] };
export interface WingFrame {
    wing_link: string; frame_id: string; datum_link_m: Vec; origin_body_m: Vec; rotation_to_body: Mat;
}
export interface WireStrip {
    panel_index: number; strip_index: number; wing_link: string; s_start_m: number; s_end_m: number;
    a_m: Vec; b_m: Vec; reference_m: Vec; valid: boolean; force_N: Vec; moment_at_reference_Nm: Vec;
}
export interface StructuralSample {
    schema: 'fcs.structural_loads.v1'; epoch: string; time_s: number; frames: WingFrame[]; strips: WireStrip[];
}
export interface ExportFrame { id: string; origin: Vec; rotation: Mat; calibration: Calibration }
export interface StripRow {
    id: number; strip: number; link: string; start: number; end: number;
    a: Vec; b: Vec; reference: Vec; frame: ExportFrame;
    current: number[]; min: number[]; max: number[]; minTime: number[]; maxTime: number[];
}
export interface StripSnapshot {
    epoch: string; rows: StripRow[]; count: number; first: number | null; last: number | null;
}
export const LOAD_COMPONENTS = ['Fx', 'Fy', 'Fz', '|F|', 'Mx', 'My', 'Mz', '|M|'] as const;
export const COMPONENT_KEYS = ['Fx', 'Fy', 'Fz', 'Fmag', 'Mx', 'My', 'Mz', 'Mmag'] as const;
export const emptySnapshot = (): StripSnapshot => ({ epoch: '', rows: [], count: 0, first: null, last: null });
export const add = (a: Vec, b: Vec): Vec => a.map((v, i) => v + b[i]) as Vec;
export const subtract = (a: Vec, b: Vec): Vec => a.map((v, i) => v - b[i]) as Vec;
export const cross = (a: Vec, b: Vec): Vec => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
export const rotate = (r: Mat, v: Vec): Vec => r.map((row) => row.reduce((sum, x, i) => sum + x*v[i], 0)) as Vec;
export const transpose = (r: Mat): Mat => [0, 1, 2].map((i) => r.map((row) => row[i])) as Mat;
const multiply = (a: Mat, b: Mat): Mat => transpose(transpose(b).map((v) => rotate(a, v)) as Mat);
const eye: Mat = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

/** CAD axes expressed in default wing axes: Rz(yaw) Ry(pitch) Rx(roll), angles in degrees. */
export function calibrationRotation(c: Calibration): Mat {
    const [r, p, y] = c.rpy.map((v) => v*Math.PI/180);
    const [sr, cr, sp, cp, sy, cy] = [Math.sin(r), Math.cos(r), Math.sin(p), Math.cos(p), Math.sin(y), Math.cos(y)];
    return [[cy*cp, cy*sp*sr-sy*cr, cy*sp*cr+sy*sr], [sy*cp, sy*sp*sr+cy*cr, sy*sp*cr-cy*sr], [-sp, cp*sr, cp*cr]];
}

const vector = (v: unknown): v is Vec => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
/** Reject incomplete/nonfinite cases rather than manufacturing a simultaneous case with gaps. */
export function validSample(s: StructuralSample): boolean {
    if (!s || s.schema !== 'fcs.structural_loads.v1' || typeof s.epoch !== 'string'
        || !Number.isFinite(s.time_s) || !Array.isArray(s.frames) || !Array.isArray(s.strips) || !s.strips.length) return false;
    const links = new Set<string>();
    for (const f of s.frames) {
        if (!f || typeof f.wing_link !== 'string' || typeof f.frame_id !== 'string' || links.has(f.wing_link)
            || !vector(f.datum_link_m) || !vector(f.origin_body_m) || !Array.isArray(f.rotation_to_body)
            || f.rotation_to_body.length !== 3 || !f.rotation_to_body.every(vector)) return false;
        const r = f.rotation_to_body;
        if (multiply(transpose(r), r).some((row, i) => row.some((x, j) => Math.abs(x-eye[i][j]) > 1e-6))
            || Math.abs(rotate(transpose(r), cross(transpose(r)[0], transpose(r)[1]))[2] - 1) > 1e-6) return false;
        links.add(f.wing_link);
    }
    const ids = new Set<number>();
    for (const r of s.strips) {
        if (!r || !r.valid || !links.has(r.wing_link) || !Number.isInteger(r.panel_index) || r.panel_index < 0
            || !Number.isInteger(r.strip_index) || r.strip_index < 0 || ids.has(r.panel_index)
            || !Number.isFinite(r.s_start_m) || !Number.isFinite(r.s_end_m) || !(r.s_end_m > r.s_start_m)
            || ![r.a_m, r.b_m, r.reference_m, r.force_N, r.moment_at_reference_Nm].every(vector)) return false;
        ids.add(r.panel_index);
    }
    return true;
}

function transformRows(s: StructuralSample, mode: LoadFrame, calibrations: Record<string, Calibration>): StripRow[] {
    const frames = new Map(s.frames.map((f) => [f.wing_link, f]));
    return s.strips.map((r) => {
        const source = frames.get(r.wing_link)!;
        const calibration = calibrations[r.wing_link] ?? DEFAULT_CALIBRATION;
        const cad = calibrationRotation(calibration);
        const rotation = mode === 'wing' ? transpose(cad) : source.rotation_to_body;
        const point = (p: Vec): Vec => mode === 'wing' ? rotate(rotation, subtract(p, calibration.origin))
            : add(rotate(rotation, p), source.origin_body_m);
        const force = rotate(rotation, r.force_N), moment = rotate(rotation, r.moment_at_reference_Nm);
        const frame: ExportFrame = mode === 'wing'
            ? { id: `${r.wing_link}/CAD`, origin: add(source.origin_body_m, rotate(source.rotation_to_body, calibration.origin)),
                rotation: multiply(source.rotation_to_body, cad), calibration }
            : { id: 'base_link_fsd', origin: [0, 0, 0], rotation: eye, calibration };
        // Moment is about the SAME physical reference point: only rotate the free couple.
        return { id: r.panel_index, strip: r.strip_index, link: r.wing_link, start: r.s_start_m, end: r.s_end_m,
            a: point(r.a_m), b: point(r.b_m), reference: point(r.reference_m), frame,
            current: [...force, Math.hypot(...force), ...moment, Math.hypot(...moment)],
            min: [], max: [], minTime: [], maxTime: [] };
    });
}

interface Extreme { value: number; snapshot: StripSnapshot }
export interface CriticalCase { id: string; criteria: string[]; snapshot: StripSnapshot }
export class FrameEnvelope {
    snapshot = emptySnapshot();
    private extremes = new Map<string, Extreme>();
    reset(): void { this.snapshot = emptySnapshot(); this.extremes.clear(); }
    private record(key: string, value: number, snapshot: StripSnapshot): void {
        for (const side of ['min', 'max'] as const) {
            const name = `${key}/${side}`, old = this.extremes.get(name);
            if (!old || (side === 'min' ? value < old.value : value > old.value)) this.extremes.set(name, { value, snapshot });
        }
    }
    accept(s: StructuralSample, rows: StripRow[]): void {
        const old = new Map(this.snapshot.rows.map((r) => [r.id, r]));
        for (const row of rows) {
            const before = old.get(row.id);
            row.min = row.current.map((v, c) => Math.min(before?.min[c] ?? Infinity, v));
            row.max = row.current.map((v, c) => Math.max(before?.max[c] ?? -Infinity, v));
            row.minTime = row.current.map((v, c) => !before || v < before.min[c] ? s.time_s : before.minTime[c]);
            row.maxTime = row.current.map((v, c) => !before || v > before.max[c] ? s.time_s : before.maxTime[c]);
        }
        const snapshot = { epoch: s.epoch, rows, count: this.snapshot.count + 1,
            first: this.snapshot.first ?? s.time_s, last: s.time_s };
        this.snapshot = snapshot;
        const caseSnapshot = { ...snapshot, rows: rows.map((r) => ({ ...r, min: [], max: [], minTime: [], maxTime: [] })) };
        const totals = new Map<string, { f: Vec; m: Vec }>();
        for (const r of rows) {
            r.current.forEach((v, c) => this.record(`${r.link}/strip_${r.strip}/${COMPONENT_KEYS[c]}`, v, caseSnapshot));
            const total = totals.get(r.link) ?? { f: [0, 0, 0] as Vec, m: [0, 0, 0] as Vec };
            const f = r.current.slice(0, 3) as Vec, m = r.current.slice(4, 7) as Vec;
            total.f = add(total.f, f);
            total.m = add(total.m, add(m, cross(r.reference, f)));
            totals.set(r.link, total);
        }
        for (const [link, { f, m }] of totals) [...f, Math.hypot(...f), ...m, Math.hypot(...m)]
            .forEach((v, c) => this.record(`${link}/total_about_frame_origin/${COMPONENT_KEYS[c]}`, v, caseSnapshot));
    }
    /** Only the final extrema's snapshots survive; no unbounded time-history buffer. */
    cases(): CriticalCase[] {
        const cases = new Map<StripSnapshot, CriticalCase>();
        for (const [criterion, { snapshot }] of this.extremes) {
            const entry = cases.get(snapshot) ?? { id: `${snapshot.epoch}:${snapshot.last}`, criteria: [], snapshot };
            entry.criteria.push(criterion);
            cases.set(snapshot, entry);
        }
        return [...cases.values()].sort((a, b) => a.snapshot.last! - b.snapshot.last!);
    }
}

export class StructuralRecorder {
    wing = new FrameEnvelope();
    vessel = new FrameEnvelope();
    calibrations: Record<string, Calibration> = {};
    latest: StructuralSample | null = null;
    rejected = 0;
    private geometry = '';
    private calibrationGeometry = '';
    reset(clearLatest = false): void {
        this.wing.reset(); this.vessel.reset(); this.rejected = 0;
        if (clearLatest) { this.latest = null; this.geometry = ''; }
    }
    setCalibration(link: string, calibration: Calibration): boolean {
        if (!vector(calibration.origin) || !vector(calibration.rpy)) return false;
        this.calibrations = { ...this.calibrations, [link]: { origin: [...calibration.origin], rpy: [...calibration.rpy] } };
        this.reset();
        // CAD alignment is often done while paused: rebase on the latest complete case now.
        if (this.latest) this.accept(this.latest);
        return true;
    }
    accept(s: StructuralSample): boolean {
        if (!validSample(s)) { this.rejected++; return false; }
        const shape = JSON.stringify([s.frames.map((f) => [f.wing_link, f.frame_id, f.datum_link_m]),
            s.strips.map((r) => [r.panel_index, r.strip_index, r.wing_link, r.s_start_m, r.s_end_m, r.a_m, r.b_m, r.reference_m])]);
        // Reconnecting to a different model must not silently reuse another wing's CAD datum.
        if (this.calibrationGeometry && shape !== this.calibrationGeometry) this.calibrations = {};
        this.calibrationGeometry = shape;
        if (this.latest && (s.epoch !== this.latest.epoch || shape !== this.geometry)) this.reset(true);
        if (this.wing.snapshot.last !== null && s.time_s <= this.wing.snapshot.last) return false;
        this.geometry = shape;
        this.latest = s;
        this.wing.accept(s, transformRows(s, 'wing', this.calibrations));
        this.vessel.accept(s, transformRows(s, 'vessel', this.calibrations));
        return true;
    }
}

interface Column { name: string; unit: string; description: string; value: (r: StripRow, s: StripSnapshot, c?: CriticalCase) => string | number }
function columns(cases: boolean): Column[] {
    const cols: Column[] = [];
    const col = (name: string, unit: string, description: string, value: Column['value']) => cols.push({ name, unit, description, value });
    col('record_type', '', 'column_description and column_unit rows describe columns; only data rows are loads.', () => 'data');
    col('schema_version', '', 'Export format version.', () => 'fcs.structural_csv.v1');
    col('load_scope', '', 'Solver panel loads including section couples; excludes body added-mass reaction, buoyancy, wave/junction drag and structural inertia. Sampled, normally 20 Hz; faster peaks may be missed. Not a complete design load case.', () => 'LL_panel_wrench_only');
    col('epoch', '', 'Simulation run identifier stored as text without integer precision loss.', (_r, s) => s.epoch);
    col('frame_id', '', 'Coordinate system for points and vectors in this row. Wing CAD frame is fixed to the part; base_link_fsd is the vessel frame.', (r) => r.frame.id);
    col('wing_link', '', 'Wing link identifier in the simulator and viewer.', (r) => r.link);
    col('strip_index', '', 'Zero-based strip index within this wing.', (r) => r.strip);
    col('panel_index', '', 'Zero-based fixed build-strip index across all wings.', (r) => r.id);
    col('time_s', 's', cases ? 'Common simulation time of ALL strips in this case.' : 'Time of the current sample; extrema have their own timestamps and need not be simultaneous.', (_r, s) => s.last ?? NaN);
    col('observed_start_s', 's', 'First accepted sample after viewer connection, reset or calibration change.', (_r, s) => s.first ?? NaN);
    col('samples', '', 'Accepted complete samples up to this sample; not the number of solver integration steps.', (_r, s) => s.count);
    if (cases) {
    col('case_id', '', 'All rows with this ID form ONE simultaneous load case across the exported surfaces.', (_r, _s, c) => c!.id);
        col('critical_criteria', '', 'Semicolon-separated final min/max criteria selecting this sample; total moments are about the output frame origin, which is not necessarily a root.', (_r, _s, c) => c!.criteria.join(';'));
    }
    col('s_start_m', 'm', 'Start arc station along the quarter chord from the first definition station; not necessarily the root. Unchanged by CAD-frame edits.', (r) => r.start);
    col('s_end_m', 'm', 'End arc station along the quarter chord.', (r) => r.end);
    col('width_m', 'm', 'Fixed strip arc width used to divide forces into N/m.', (r) => r.end-r.start);
    for (const key of ['a', 'b', 'reference'] as const) for (let i = 0; i < 3; i++) col(`${key}_${'xyz'[i]}_m`, 'm',
        key === 'reference' ? `Strip wrench reference point, ${'xyz'[i]} coordinate in frame_id. Apply force here AND the moment_at_reference couple; not a recovered centre of pressure.`
            : `Fixed quarter-chord strip endpoint ${key}, ${'xyz'[i]} coordinate in frame_id.`, (r) => r[key][i]);
    for (let i = 0; i < 3; i++) col(`frame_origin_body_${'xyz'[i]}_m`, 'm', 'Output frame origin in vessel base_link_fsd at time_s. For a wing frame this moves with articulation.', (r) => r.frame.origin[i]);
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) col(`frame_to_body_R${i+1}${j+1}`, '',
        `Rotation matrix row ${i+1}, column ${j+1}: p_body = R*p_frame + origin_body; F_body = R*F_frame. M_at_reference rotates without translation because its physical reference point moves with the coordinates.`, (r) => r.frame.rotation[i][j]);
    for (let i = 0; i < 3; i++) {
        col(`cad_origin_default_${'xyz'[i]}_m`, 'm', 'User CAD origin in the default first-quarter-chord-station wing frame; defaults to zero. Frame axes initially parallel to vessel FSD at zero articulation.', (r) => r.frame.calibration.origin[i]);
        col(`cad_${['roll', 'pitch', 'yaw'][i]}_deg`, 'deg', 'CAD axes relative to the default wing frame: Rz(yaw)*Ry(pitch)*Rx(roll), degrees.', (r) => r.frame.calibration.rpy[i]);
    }
    COMPONENT_KEYS.forEach((key, c) => {
        const force = c < 4, unit = force ? 'N' : 'Nm';
        const meaning = force ? 'Integrated strip force' : 'Residual strip moment about reference_x/y/z_m; includes redistributed lever-arm and section-couple effects. Apply together with force';
        const prefix = force ? key : `${key}_at_reference`;
        const stats = cases ? ['current'] as const : ['current', 'min', 'max'] as const;
        for (const stat of stats) col(`${prefix}_${stat}_${unit}`, unit, `${meaning}. ${stat === 'current' ? 'Value at time_s.' : `Signed ${stat} in this output frame; may occur at another time than other extrema. Screening envelope, not a simultaneous case.`} ${key.endsWith('mag') ? 'Euclidean magnitude from simultaneous components.' : 'Component along the named output-frame axis.'}`, (r) => r[stat][c]);
        if (!cases) for (const stat of ['min', 'max'] as const) col(`${prefix}_${stat}_time_s`, 's', `Simulation time of ${prefix} ${stat}; critical-case export contains simultaneous strips at retained extrema.`, (r) => r[`${stat}Time`][c]);
        if (force) for (const stat of stats) col(`${key}_${stat}_N_per_m`, 'N/m', `Integrated ${key} ${stat} divided by this fixed strip's arc width; assumes piecewise-constant panel wrench redistribution.`, (r) => r[stat][c]/(r.end-r.start));
    });
    return cols;
}
const cell = (v: string | number): string => typeof v === 'number' ? Number.isFinite(v) ? String(v) : '' : `"${v.replaceAll('"', '""')}"`;
/** A rectangular standard CSV. Filter record_type=data for FEA; descriptions live in the file. */
export function structuralCsv(envelope: FrameEnvelope, kind: 'envelope' | 'cases', links?: readonly string[]): string {
    const cols = columns(kind === 'cases');
    const lines: (string | number)[][] = [cols.map((c) => c.name),
        cols.map((c, i) => i === 0 ? 'column_description' : c.description),
        cols.map((c, i) => i === 0 ? 'column_unit' : c.unit)];
    for (const entry of scopedCases(envelope, kind, links)) for (const row of entry.snapshot.rows) lines.push(cols.map((c) => c.value(row, entry.snapshot, entry)));
    return lines.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n';
}

export const elevatorLinks = (links: readonly string[]): string[] => links.filter((link) => /^elevator(?:_|$)/i.test(link));

/** Filter selecting criteria as well as rows, excluding events critical only to other wings. */
function scopedCases(envelope: FrameEnvelope, kind: 'envelope' | 'cases', links?: readonly string[]): CriticalCase[] {
    const selected = links ? new Set(links) : null;
    const cases: CriticalCase[] = kind === 'cases' ? envelope.cases() : [{ id: '', criteria: [], snapshot: envelope.snapshot }];
    return cases.map((entry) => ({ ...entry,
        criteria: selected ? entry.criteria.filter((c) => selected.has(c.split('/')[0])) : entry.criteria,
        snapshot: { ...entry.snapshot, rows: entry.snapshot.rows.filter((r) => !selected || selected.has(r.link)) },
    })).filter((entry) => entry.snapshot.rows.length && (kind !== 'cases' || entry.criteria.length));
}

const caseCompactNames = ['record_type', 'case_id', 'time_s', 'surface', 'frame_id', 'strip', 's_m',
    'x_m', 'y_m', 'z_m', 'Fx_N', 'Fy_N', 'Fz_N', 'Mx_Nm', 'My_Nm', 'Mz_Nm'];
const caseCompactSource = ['record_type', 'case_id', 'time_s', 'wing_link', 'frame_id', 'strip_index', '',
    'reference_x_m', 'reference_y_m', 'reference_z_m', 'Fx_current_N', 'Fy_current_N', 'Fz_current_N',
    'Mx_at_reference_current_Nm', 'My_at_reference_current_Nm', 'Mz_at_reference_current_Nm'];

function describedCsv(cols: Column[], cases: CriticalCase[]): string {
    const lines: (string | number)[][] = [cols.map((c) => c.name),
        cols.map((c, i) => i === 0 ? 'column_description' : c.description),
        cols.map((c, i) => i === 0 ? 'column_unit' : c.unit)];
    for (const entry of cases) for (const row of entry.snapshot.rows) lines.push(cols.map((c) => c.value(row, entry.snapshot, entry)));
    return lines.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n';
}

/** Six load components at one reference point; verbose frame transforms stay in a companion CSV. */
export function compactStructuralCsv(envelope: FrameEnvelope, kind: 'envelope' | 'cases', links: readonly string[], component = 2, perMetre = false): string {
    const full = columns(kind === 'cases');
    const get = (source: string, name = source): Column => ({ ...full.find((c) => c.name === source)!, name });
    const station: Column = { name: 's_m', unit: 'm', description: 'Strip centre arc station along this surface quarter chord from its first definition station, not necessarily the root.', value: (r) => (r.start+r.end)/2 };
    let cols: Column[];
    if (kind === 'cases') {
        cols = caseCompactNames.map((name, i) => caseCompactSource[i] ? get(caseCompactSource[i], name) : station);
        for (const col of cols) col.description = col.description.replaceAll('reference_x/y/z_m', 'x_m/y_m/z_m');
        cols.find((c) => c.name === 'frame_id')!.description += ' Transform and datum settings are in the companion frame-info CSV, joined by case_id and surface/wing_link.';
        cols.find((c) => c.name === 'Fx_N')!.description += ' Solver panel loads only; excludes body added-mass reaction, buoyancy, wave/junction drag and structural inertia. Normally sampled at 20 Hz; faster peaks may be missed.';
    }
    else {
        const c = Math.max(0, Math.min(7, Math.trunc(component)));
        const density = perMetre && c < 4;
        const unit = c >= 4 ? 'Nm' : density ? 'N/m' : 'N';
        cols = [get('record_type'), get('wing_link', 'surface'), get('frame_id'), get('strip_index', 'strip'), station,
            { name: 'component', unit: '', description: 'Selected load component; moment components are residual couples about each strip reference point. Independent extrema are not one simultaneous case; use the cases export for FEA.', value: () => COMPONENT_KEYS[c] },
            { name: 'unit', unit: '', description: 'Unit for current/min/max values. N/m is force divided by the fixed strip width; Nm is moment, not N/m.', value: () => unit }];
        for (const stat of ['current', 'min', 'max'] as const) {
            cols.push({ name: stat, unit, description: `${stat} value of the selected component in frame_id. The min/max envelope is for screening; other components and strips can peak at other times.`, value: (r) => r[stat][c]/(density ? r.end-r.start : 1) });
            if (stat !== 'current') cols.push({ name: `${stat}_time_s`, unit: 's', description: `Simulation time of this strip's ${stat}.`, value: (r) => r[`${stat}Time`][c] });
        }
    }
    return describedCsv(cols, scopedCases(envelope, kind, links));
}

/** One row per case and surface: all CAD transforms, provenance and criteria outside the load table. */
export function structuralFrameCsv(envelope: FrameEnvelope, kind: 'envelope' | 'cases', links: readonly string[]): string {
    const cols = columns(kind === 'cases').filter((c) => ['record_type', 'schema_version', 'load_scope', 'epoch',
        'case_id', 'time_s', 'observed_start_s', 'samples', 'critical_criteria', 'wing_link', 'frame_id'].includes(c.name)
        || c.name.startsWith('frame_origin_') || c.name.startsWith('frame_to_body_') || c.name.startsWith('cad_'));
    const cases = scopedCases(envelope, kind, links).map((entry) => {
        const seen = new Set<string>();
        return { ...entry, snapshot: { ...entry.snapshot, rows: entry.snapshot.rows.filter((r) => {
            if (seen.has(r.link)) return false;
            seen.add(r.link); return true;
        }) } };
    });
    return describedCsv(cols, cases);
}
