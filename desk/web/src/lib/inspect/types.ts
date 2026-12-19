// A controller's document, as fcs-poc-pycontrol writes it (`fcs_poc_pycontrol.inspection`, version 9):
// the model with its units, what the MPC is made of, the diagram, and operating points. Values are
// SI at full precision; `unit` is null where none is declared. `null` means unbounded for a `low`,
// `high` or `limit`. parse.ts checks a JSON value against these shapes, key for key.

export const VERSION = 9;

export type Kind = 'craft' | 'regulating' | 'tracking';
export type Unit = string | null;

export interface Document {
	version: typeof VERSION;
	/** What was declared (model, controller, diagram), not where or when: 16 hex digits. */
	id: string;
	name: string;
	kind: Kind;
	/** The exporter's: which vessel, which strategy, when. */
	origin?: Record<string, unknown>;
	model: Model;
	/** sha256 of what the id covers and the document does not show. */
	digests: { equations: string; parts: Record<string, string>; terminal?: string };
	/** Absent for a craft. */
	controller?: Controller;
	diagram: Diagram;
	points: Point[];
}

export interface Model {
	states: { name: string; size: number; unit: Unit; part: string | null }[];
	controls: { name: string; unit: Unit }[];
	parameters: {
		name: string;
		scope: 'stage' | 'global';
		nominal: number[];
		unit: Unit;
		part: string | null;
	}[];
	limits: {
		name: string;
		part: string | null;
		low: number | null;
		high: number | null;
		unit: Unit;
	}[];
	environment: { rho: number; g: number; wave: string };
}

export type Role = 'state' | 'control' | 'error' | 'control_from_trim' | 'rate' | 'offset';

/** The six axes of a wrench, in the order every wrench is written. */
export const AXES = ['surge', 'sway', 'heave', 'roll', 'pitch', 'yaw'] as const;
export type Axis = (typeof AXES)[number];

export interface Controller {
	horizon: { duration: number; stages: number };
	/** Every source a step can answer with. */
	sources: string[];
	/** `key` is the weight's live name. */
	cost: { key: string; name: string; role: Role; weight: number }[];
	/** A tracking MPC's artificial trim. */
	trim?: {
		unknowns: {
			name: string;
			low: number | null;
			high: number | null;
			guess: number;
			unit: Unit;
		}[];
		steady: number;
		faces: number;
	};
	/** A tracking MPC's; null until it is designed. */
	terminal?: { kind: 'equality' | 'set'; alpha: number | null; gains: number } | null;
	/** `limit` and `measure` are null while the terminal ingredient is not designed. */
	acceptance?: {
		check: string;
		tolerance: number | null;
		limit: number | null;
		measure: string | null;
	}[];
	bounds: { name: string; low: number | null; high: number | null; unit: Unit }[];
	limits: { name: string; hard: boolean }[];
	slack: { l1: number; l2: number };
	cost_scaling: { stage: number; end: number };
	recovery: {
		iterations: number;
		reseed_after: number;
		timing_tolerance: number;
		report_gap: boolean;
		trust: { shrink: number; grow: number; floor: number } | null;
	};
	solver: {
		nlp: string;
		qp: string;
		qp_iter_max: number;
		qp_cycle_tol: number;
		integrator: string;
		hessian: string;
	};
	/** The checks a plan needs to be 1 to be flown. */
	requires: string[];
	/** Every check a step reports. */
	checks: string[];
	observer: {
		parameter: string;
		time_constant: number;
		axes: { axis: Axis; limit: number | null; unit: string }[];
	} | null;
}

export type BlockRole = 'craft' | 'part' | 'mpc' | 'observer' | 'setpoints' | 'sensors' | 'host';
/** 'reference': a setpoint as a host hands it to the controller (governed, slewed, targeted). */
export type Flow = 'command' | 'signal' | 'setpoint' | 'reference' | 'state' | 'estimate';

export interface Port {
	name: string;
	flow: Flow;
	/** The name of what it carries: the key a live value is found by. */
	carries: string;
	size: number;
	unit: Unit;
}

export interface Field {
	name: string;
	/** A number, a string, null, nested lists of numbers, or a nested record's type name. */
	value: unknown;
	unit: Unit;
	/** A nested record's own fields. */
	fields?: Field[];
}

export interface Block {
	name: string;
	role: BlockRole;
	type: string;
	/** The block it is inside (a part's craft), null at the top. */
	parent: string | null;
	inputs: Port[];
	outputs: Port[];
	fields: Field[];
}

export interface End {
	block: string;
	port: string;
}

export interface Connection {
	/** An output. */
	source: End;
	/** An input. */
	target: End;
	/** Closes a loop (a command told back to the observer). */
	feedback: boolean;
}

export interface Diagram {
	blocks: Block[];
	connections: Connection[];
}

export type TrimRole = 'pinned' | 'solved' | 'derived';

export interface Quantity {
	name: string;
	value: number;
	unit: Unit;
}

/** An analysis at a point, or why there is none. */
export type Failed = { error: string; kind: string };

export interface Breakdown {
	axes: string[];
	units: string[];
	parts: {
		name: string;
		wrench: number[];
		signals: { name: string; values: number[]; unit: Unit }[];
		rigid_mass?: number[][];
		added_mass?: number[][];
	}[];
	/** The rigid body's own Coriolis wrench, which no part adds. */
	coriolis: number[];
	/** The net wrench: the parts' sum and `coriolis`. */
	total: number[];
	nu_dot: number[];
	/** The total less (M_RB + M_A)·nu_dot. */
	closure: number[];
}

export interface Linear {
	states: { name: string; unit: Unit }[];
	inputs: { name: string; unit: Unit }[];
	a: number[][];
	b: number[][];
	poles: { re: number; im: number; unit: string }[];
}

export interface Point {
	label: string;
	x: number[];
	u: number[];
	parameters: string;
	flight: Quantity[];
	trim?: { values: (Quantity & { role: TrimRole })[]; residual: number };
	breakdown: Breakdown | Failed;
	linear: Linear | Failed;
}

export const failed = (analysis: object): analysis is Failed => 'error' in analysis;
