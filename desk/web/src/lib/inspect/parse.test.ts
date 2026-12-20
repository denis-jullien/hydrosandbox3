import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { NotADocument, parse, parseText } from './parse';
import { decodeStep, type Step } from './stepStore';

const text = (name: string) => readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8');
const FIXTURES = [
	'document-craft',
	'document-regulating',
	'document-tracking',
	'sifly-tracking',
	'sifly-mpc',
	'sifly-lqi'
];
const craft = () => JSON.parse(text('document-craft'));

describe('a controller document', () => {
	it.each(FIXTURES)("pycontrol's %s is read as it is", (name) => {
		const found = parseText(text(name));
		expect(found.version).toBe(9);
		expect(found.id).toMatch(/^[0-9a-f]{16}$/);
		expect(found.controller === undefined).toBe(found.kind === 'craft');
	});

	it('of another version is refused by name: this viewer reads one', () => {
		expect(() => parse({ ...craft(), version: 4 })).toThrow(
			'this viewer reads version 9 documents, got version 4'
		);
		expect(() => parse({ ...craft(), version: 2 })).toThrow(NotADocument);
		expect(() => parse({ hello: 'world' })).toThrow('it has no version');
		expect(() => parseText('{')).toThrow('not JSON');
	});

	it('with a key the viewer does not know is refused, wherever the key is', () => {
		expect(() => parse({ ...craft(), extra: 1 })).toThrow(
			'document.extra: a key this viewer does not know'
		);
		const deep = craft();
		deep.diagram.blocks[1].inputs = [
			{ name: 'a', flow: 'command', carries: 'a', size: 1, unit: null, colour: 'red' }
		];
		expect(() => parse(deep)).toThrow(
			'document.diagram.blocks[1].inputs[0].colour: a key this viewer does not know'
		);
	});

	it('with a digest key it does not know is refused', () => {
		const deep = craft();
		deep.digests.zzz = 'x';
		expect(() => parse(deep)).toThrow('document.digests.zzz: a key this viewer does not know');
		const controller = JSON.parse(text('sifly-tracking'));
		controller.controller.zzz = 1;
		expect(() => parse(controller)).toThrow(
			'document.controller.zzz: a key this viewer does not know'
		);
	});

	it('reads what version 9 adds from the SiFly tracking document', () => {
		const found = parseText(text('sifly-tracking'));
		expect(found.digests.equations).toMatch(/^[0-9a-f]+$/);
		expect(Object.keys(found.digests.parts).length).toBeGreaterThan(0);
		expect(found.digests.terminal).toMatch(/^[0-9a-f]+$/);
		const c = found.controller!;
		expect(c.checks.length).toBeGreaterThan(0);
		expect(c.requires.every((r) => c.checks.includes(r))).toBe(true);
		expect(c.solver.nlp).toBe('SQP_RTI');
		expect(c.recovery.iterations).toBeGreaterThan(0);
		expect(c.cost_scaling.stage).toBeGreaterThan(0);
		const roles = found.points.flatMap((p) => p.trim?.values.map((v) => v.role) ?? []);
		expect(roles.length).toBeGreaterThan(0);
		expect(roles.every((r) => ['pinned', 'solved', 'derived'].includes(r))).toBe(true);
		const breakdown = found.points[0].breakdown;
		expect('closure' in breakdown && breakdown.closure.length).toBe(6);
	});

	// The latched document of the FS2 node `fcs_sifly_controller` with `strategy:=lqi` and two of
	// its ControllerStep messages (the fields of `message_to_ordereddict`), kept 2026-12-20 from a
	// lockstep plant of the direct loop. Its kind is `craft`: pycontrol writes the kind of the
	// composition, and the `lqi` composition has that kind.
	it('of the lqi node is read, and its steps decode against it', () => {
		const found = parseText(text('sifly-lqi'));
		expect(found.kind).toBe('craft');
		expect(found.origin).toMatchObject({ vessel: 'sifly', strategy: 'lqi' });
		const states = found.model.states.reduce((n, s) => n + s.size, 0);
		const steps = JSON.parse(text('sifly-lqi-steps')).map(decodeStep);
		expect(steps.map((s: Step) => s.step)).toEqual([0, 10]);
		for (const step of steps) {
			expect(step.document).toBe(found.id);
			expect(step.x.length).toBe(states);
			expect(step.u.length).toBe(found.model.controls.length);
			expect(step.x.every(Number.isFinite)).toBe(true);
		}
	});

	it('with a missing or mistyped value says where', () => {
		const missing = craft();
		delete missing.model.environment;
		expect(() => parse(missing)).toThrow('document.model.environment: missing');
		const mistyped = craft();
		mistyped.points[0].x[0] = 'zero';
		expect(() => parse(mistyped)).toThrow(
			'document.points[0].x[0]: expected a finite number, got string'
		);
		const role = craft();
		role.diagram.blocks[0].role = 'boat';
		expect(() => parse(role)).toThrow(
			'document.diagram.blocks[0].role: expected one of craft, part'
		);
	});

	it('is consistent: a parent is a block, a craft has no controller', () => {
		const orphan = craft();
		orphan.diagram.blocks[1].parent = 'nowhere';
		expect(() => parse(orphan)).toThrow('is inside nowhere, which is no block');
		const regulating = JSON.parse(text('document-regulating'));
		delete regulating.controller;
		expect(() => parse(regulating)).toThrow('a regulating has one');
	});

	it('with a key every object inherits is refused like any other it does not know', () => {
		for (const key of ['constructor', 'toString', '__proto__'])
			expect(() => parseText(text('document-craft').replace('{', `{"${key}": 1,`))).toThrow(
				`document.${key}: a key this viewer does not know`
			);
	});

	it('names each thing once where the views key on it', () => {
		const refused = (change: (document: any) => void, name = 'document-craft') => {
			const changed = JSON.parse(text(name));
			change(changed);
			return expect(() => parse(changed));
		};
		refused((d) => (d.diagram.blocks[3].name = 'body')).toThrow(
			'document.diagram.blocks[3].name: body is there twice'
		);
		refused((d) => d.diagram.blocks[3].outputs.push(d.diagram.blocks[3].outputs[0])).toThrow(
			'document.diagram.blocks[3].outputs[2].name: speed is there twice'
		);
		refused((d) => {
			const fields = d.diagram.blocks.find((b: any) => b.fields.length).fields;
			fields.push(fields[0]);
		}).toThrow(/^document\.diagram\.blocks\[\d+\]\.fields\[\d+\]\.name: \S+ is there twice$/);
		refused((d) => d.model.states.push(d.model.states[0])).toThrow(
			/^document\.model\.states\[\d+\]\.name: \S+ is there twice$/
		);
		refused((d) => {
			const parts = d.points[0].breakdown.parts;
			parts.push(parts[0]);
		}).toThrow(/^document\.points\[0\]\.breakdown\.parts\[\d+\]\.name: body is there twice$/);
		refused((d) => {
			d.controller.cost[1].key = d.controller.cost[0].key;
		}, 'sifly-tracking').toThrow('document.controller.cost[1].key: height is there twice');
		refused((d) => {
			d.controller.acceptance[1].check = 'residual';
		}, 'sifly-tracking').toThrow(
			'document.controller.acceptance[1].check: residual is there twice'
		);
		// an input and an output of one name are two ports: the MPC is given a command's reference
		expect(() => parseText(text('sifly-mpc'))).not.toThrow();
	});

	it('wires an output of a block to an input of a block, and nothing else', () => {
		const wired = (end: 'source' | 'target', over: object) => {
			const changed = JSON.parse(text('document-craft'));
			Object.assign(changed.diagram.connections[0][end], over);
			return expect(() => parse(changed));
		};
		expect(craft().diagram.connections[0]).toMatchObject({
			source: { block: 'shaft', port: 'speed' },
			target: { block: 'push', port: 'shaft.speed' }
		});
		wired('source', { block: 'engine' }).toThrow(
			'document.diagram.connections[0].source: engine is no block'
		);
		wired('target', { port: 'thrust' }).toThrow(
			'document.diagram.connections[0].target: push has no input thrust'
		);
		// an input is not where a wire starts
		wired('source', { port: 'cmd' }).toThrow(
			'document.diagram.connections[0].source: shaft has no output cmd'
		);
	});

	it('puts no block inside itself, however far up', () => {
		const looped = craft();
		looped.diagram.blocks[0].parent = 'shaft';
		expect(() => parse(looped)).toThrow('document.diagram: craft is inside itself');
	});

	it("has an observer on the six axes, each once: a row reads the step's estimate by it", () => {
		const observer = () => JSON.parse(text('document-regulating'));
		const sideways = observer();
		sideways.controller.observer.axes[0].axis = 'forward';
		expect(() => parse(sideways)).toThrow(
			'document.controller.observer.axes[0].axis: expected one of surge, sway, heave, roll, pitch, yaw'
		);
		const twice = observer();
		twice.controller.observer.axes.push(twice.controller.observer.axes[0]);
		expect(() => parse(twice)).toThrow(
			'document.controller.observer.axes[1].axis: surge is there twice'
		);
	});

	it("has points as long as what reads them: the model's states and controls, the six axes", () => {
		const at = (change: (point: any) => void) => {
			const changed = craft();
			change(changed.points[0]);
			return expect(() => parse(changed));
		};
		at((p) => p.x.pop()).toThrow('document.points[0].x: 13 values for 14 states of the model');
		at((p) => p.u.pop()).toThrow('document.points[0].u: 0 values for 1 controls of the model');
		at((p) => p.breakdown.total.pop()).toThrow(
			'document.points[0].breakdown.total: expected 6 values, got 5'
		);
		at((p) => p.breakdown.parts[1].wrench.push(0)).toThrow(
			'document.points[0].breakdown.parts[1].wrench: expected 6 values, got 7'
		);
		at((p) => p.breakdown.axes.pop()).toThrow(
			'document.points[0].breakdown.axes: expected 6 values, got 5'
		);
		at((p) => p.linear.states.pop()).toThrow('document.points[0].linear.a: 10 values for 9 states');
		at((p) => p.linear.a[2].pop()).toThrow(
			'document.points[0].linear.a[2]: 9 values for 10 states'
		);
		at((p) => p.linear.b[4].push(0)).toThrow(
			'document.points[0].linear.b[4]: 2 values for 1 inputs'
		);
		at((p) => p.linear.b.pop()).toThrow('document.points[0].linear.b: 9 values for 10 states');
	});

	it('keeps an analysis that failed at a point as its reason', () => {
		const failed = craft();
		const why = { error: 'not finite at this state: x', kind: 'not finite' };
		failed.points[0].linear = why;
		expect(parse(failed).points[0].linear).toEqual(why);
		failed.points[0].breakdown = { error: 'singular', kind: 'ValueError' };
		expect(parse(failed).points[0].breakdown).toEqual({ error: 'singular', kind: 'ValueError' });
		failed.points[0].linear = { ...why, zzz: 1 };
		expect(() => parse(failed)).toThrow(
			'document.points[0].linear.zzz: a key this viewer does not know'
		);
	});
});
