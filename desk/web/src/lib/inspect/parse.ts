// A JSON value as a controller document, or the reason it is not one. Strict: this viewer reads
// exactly one version, and a key it does not know is refused, not ignored (a document that says
// more than the viewer shows would be shown as if it said less).

import { AXES, failed, VERSION, type Document } from './types';

export class NotADocument extends Error {}

type Check = (value: unknown, at: string) => void;

const fail = (at: string, expected: string, value: unknown): never => {
	const got = value === null ? 'null' : Array.isArray(value) ? 'a list' : typeof value;
	throw new NotADocument(`${at}: expected ${expected}, got ${got}`);
};

const string: Check = (v, at) => {
	if (typeof v !== 'string') fail(at, 'a string', v);
};
const number: Check = (v, at) => {
	if (typeof v !== 'number' || !Number.isFinite(v)) fail(at, 'a finite number', v);
};
const boolean: Check = (v, at) => {
	if (typeof v !== 'boolean') fail(at, 'true or false', v);
};
const anything: Check = () => {};
const nullable =
	(check: Check): Check =>
	(v, at) => {
		if (v !== null) check(v, at);
	};
const oneOf =
	(...values: string[]): Check =>
	(v, at) => {
		if (typeof v !== 'string' || !values.includes(v)) fail(at, `one of ${values.join(', ')}`, v);
	};
const list =
	(check: Check): Check =>
	(v, at) => {
		if (!Array.isArray(v)) return fail(at, 'a list', v);
		v.forEach((item, i) => check(item, `${at}[${i}]`));
	};
/** A list of exactly `length` items. */
const sized =
	(length: number, check: Check): Check =>
	(v, at) => {
		list(check)(v, at);
		const got = (v as unknown[]).length;
		if (got !== length) throw new NotADocument(`${at}: expected ${length} values, got ${got}`);
	};
/** A list of records with a `key` each its own: the views key their rows on it. */
const keyed =
	(check: Check, key = 'name'): Check =>
	(v, at) => {
		list(check)(v, at);
		const seen = new Set<unknown>();
		(v as Record<string, unknown>[]).forEach((item, i) => {
			if (seen.has(item[key]))
				throw new NotADocument(`${at}[${i}].${key}: ${item[key]} is there twice`);
			seen.add(item[key]);
		});
	};
/** `failure` when the value has an `error`, else `result`: a fault is then named in the right one. */
const failedOr =
	(failure: Check, result: Check): Check =>
	(v, at) => {
		const failed = typeof v === 'object' && v !== null && Object.hasOwn(v, 'error');
		(failed ? failure : result)(v, at);
	};
/** An object with exactly these keys: `required` all present, `optional` maybe, no other. */
const record =
	(required: Record<string, Check>, optional: Record<string, Check> = {}): Check =>
	(v, at) => {
		if (typeof v !== 'object' || v === null || Array.isArray(v)) return fail(at, 'an object', v);
		const value = v as Record<string, unknown>;
		// own keys only: `constructor` is a key of every object's prototype
		for (const key of Object.keys(value))
			if (!Object.hasOwn(required, key) && !Object.hasOwn(optional, key))
				throw new NotADocument(`${at}.${key}: a key this viewer does not know`);
		for (const [key, check] of Object.entries(required)) {
			if (!Object.hasOwn(value, key)) throw new NotADocument(`${at}.${key}: missing`);
			check(value[key], `${at}.${key}`);
		}
		for (const [key, check] of Object.entries(optional))
			if (Object.hasOwn(value, key)) check(value[key], `${at}.${key}`);
	};

const unit = nullable(string);
const bound = nullable(number);
const numbers = list(number);
const matrix = list(numbers);
const wrench = sized(AXES.length, number);
const quantity = record({ name: string, value: number, unit });
const digest = string;
const digests = record(
	{
		equations: digest,
		parts: (v, at) => {
			if (typeof v !== 'object' || v === null || Array.isArray(v)) return fail(at, 'an object', v);
			for (const [key, value] of Object.entries(v)) digest(value, `${at}.${key}`);
		}
	},
	{ terminal: digest }
);

const port = record({
	name: string,
	flow: oneOf('command', 'signal', 'setpoint', 'reference', 'state', 'estimate'),
	carries: string,
	size: number,
	unit
});
const field: Check = (v, at) =>
	record({ name: string, value: anything, unit }, { fields: keyed(field) })(v, at);
const block = record({
	name: string,
	role: oneOf('craft', 'part', 'mpc', 'observer', 'setpoints', 'sensors', 'host'),
	type: string,
	parent: nullable(string),
	inputs: keyed(port),
	outputs: keyed(port),
	fields: keyed(field)
});
const end = record({ block: string, port: string });

const model = record({
	states: keyed(record({ name: string, size: number, unit, part: nullable(string) })),
	controls: keyed(record({ name: string, unit })),
	parameters: list(
		record({
			name: string,
			scope: oneOf('stage', 'global'),
			nominal: numbers,
			unit,
			part: nullable(string)
		})
	),
	limits: keyed(record({ name: string, part: nullable(string), low: bound, high: bound, unit })),
	environment: record({ rho: number, g: number, wave: string })
});

const controller = record(
	{
		horizon: record({ duration: number, stages: number }),
		sources: list(string),
		cost: keyed(
			record({
				key: string,
				name: string,
				role: oneOf('state', 'control', 'error', 'control_from_trim', 'rate', 'offset'),
				weight: number
			}),
			'key'
		),
		bounds: keyed(record({ name: string, low: bound, high: bound, unit })),
		limits: keyed(record({ name: string, hard: boolean })),
		slack: record({ l1: number, l2: number }),
		cost_scaling: record({ stage: number, end: number }),
		recovery: record({
			iterations: number,
			reseed_after: number,
			timing_tolerance: number,
			report_gap: boolean,
			trust: nullable(record({ shrink: number, grow: number, floor: number }))
		}),
		solver: record({
			nlp: string,
			qp: string,
			qp_iter_max: number,
			qp_cycle_tol: number,
			integrator: string,
			hessian: string
		}),
		requires: list(string),
		checks: list(string),
		observer: nullable(
			record({
				parameter: string,
				time_constant: number,
				axes: keyed(record({ axis: oneOf(...AXES), limit: bound, unit: string }), 'axis')
			})
		)
	},
	{
		trim: record({
			unknowns: keyed(record({ name: string, low: bound, high: bound, guess: number, unit })),
			steady: number,
			faces: number
		}),
		terminal: nullable(
			record({ kind: oneOf('equality', 'set'), alpha: nullable(number), gains: number })
		),
		acceptance: keyed(
			record({
				check: string,
				tolerance: nullable(number),
				limit: nullable(number),
				measure: nullable(string)
			}),
			'check'
		)
	}
);

const failure = record({ error: string, kind: string });
const breakdown = record({
	axes: sized(AXES.length, string),
	units: sized(AXES.length, string),
	parts: keyed(
		record(
			{
				name: string,
				wrench,
				signals: keyed(record({ name: string, values: numbers, unit }))
			},
			{ rigid_mass: sized(AXES.length, wrench), added_mass: sized(AXES.length, wrench) }
		)
	),
	coriolis: wrench,
	total: wrench,
	nu_dot: wrench,
	closure: wrench
});
const linear = record({
	states: keyed(record({ name: string, unit })),
	inputs: keyed(record({ name: string, unit })),
	a: matrix,
	b: matrix,
	poles: list(record({ re: number, im: number, unit: string }))
});
const point = record(
	{
		label: string,
		x: numbers,
		u: numbers,
		parameters: string,
		flight: keyed(quantity),
		breakdown: failedOr(failure, breakdown),
		linear: failedOr(failure, linear)
	},
	{
		trim: record({
			values: keyed(
				record({
					name: string,
					value: number,
					unit,
					role: oneOf('pinned', 'solved', 'derived')
				})
			),
			residual: number
		})
	}
);

const document = record(
	{
		version: number,
		id: string,
		name: string,
		kind: oneOf('craft', 'regulating', 'tracking'),
		model,
		digests,
		diagram: record({
			blocks: keyed(block),
			connections: list(record({ source: end, target: end, feedback: boolean }))
		}),
		points: list(point)
	},
	{ origin: anything, controller }
);

/**
 * What a shape cannot say: a block is inside a block and never inside itself, a wire runs from an
 * output to an input of the document, and a point's lists are as long as what they are read by.
 */
function consistent(found: Document): void {
	const { blocks, connections } = found.diagram;
	const parentOf = new Map(blocks.map((b) => [b.name, b.parent]));
	for (const b of blocks) {
		if (b.parent !== null && !parentOf.has(b.parent))
			throw new NotADocument(
				`document.diagram: ${b.name} is inside ${b.parent}, which is no block`
			);
		const above = new Set([b.name]);
		for (let up = b.parent; up != null; up = parentOf.get(up) ?? null) {
			if (above.has(up)) throw new NotADocument(`document.diagram: ${up} is inside itself`);
			above.add(up);
		}
	}
	const sides = {
		source: new Map(blocks.map((b) => [b.name, b.outputs.map((p) => p.name)])),
		target: new Map(blocks.map((b) => [b.name, b.inputs.map((p) => p.name)]))
	};
	connections.forEach((c, i) => {
		for (const side of ['source', 'target'] as const) {
			const at = `document.diagram.connections[${i}].${side}`;
			const { block, port } = c[side];
			const ports = sides[side].get(block);
			if (!ports) throw new NotADocument(`${at}: ${block} is no block`);
			if (!ports.includes(port))
				throw new NotADocument(
					`${at}: ${block} has no ${side === 'source' ? 'output' : 'input'} ${port}`
				);
		}
	});
	if ((found.kind === 'craft') !== (found.controller === undefined))
		throw new NotADocument(
			`document.controller: a ${found.kind} ${found.kind === 'craft' ? 'has none' : 'has one'}`
		);

	const long = (at: string, values: unknown[], length: number, of: string) => {
		if (values.length !== length)
			throw new NotADocument(`${at}: ${values.length} values for ${length} ${of}`);
	};
	const size = found.model.states.reduce((n, s) => n + s.size, 0);
	found.points.forEach((point, i) => {
		const at = `document.points[${i}]`;
		long(`${at}.x`, point.x, size, 'states of the model');
		long(`${at}.u`, point.u, found.model.controls.length, 'controls of the model');
		if (failed(point.linear)) return;
		const { a, b, states, inputs } = point.linear;
		long(`${at}.linear.a`, a, states.length, 'states');
		long(`${at}.linear.b`, b, states.length, 'states');
		a.forEach((row, j) => long(`${at}.linear.a[${j}]`, row, states.length, 'states'));
		b.forEach((row, j) => long(`${at}.linear.b[${j}]`, row, inputs.length, 'inputs'));
	});
}

/** `value` as a document; NotADocument says where it is not one. */
export function parse(value: unknown): Document {
	const version = (value as { version?: unknown } | null)?.version;
	if (typeof version !== 'number')
		throw new NotADocument('not a controller document: it has no version');
	if (version !== VERSION)
		throw new NotADocument(
			`this viewer reads version ${VERSION} documents, got version ${version}`
		);
	document(value, 'document');
	const found = value as Document;
	consistent(found);
	return found;
}

/** A document from JSON text. */
export function parseText(text: string): Document {
	let value: unknown;
	try {
		value = JSON.parse(text);
	} catch (error) {
		throw new NotADocument(`not JSON: ${(error as Error).message}`);
	}
	return parse(value);
}
