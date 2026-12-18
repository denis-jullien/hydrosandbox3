import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { blockRows, shownRows, type Row } from './blockRows';
import { parseText } from './parse';
import { step } from './testing/steps';
import type { Block } from './types';

const text = (name: string) => readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8');
const regulating = parseText(text('document-regulating'));
const point = regulating.points[0];
const block = (name: string) => regulating.diagram.blocks.find((b) => b.name === name)!;
const brief = (rows: Row[]) =>
	rows.map((row) => [row.depth, row.name, row.value, row.now, row.unit]);

describe("a block's rows", () => {
	it("are a part's wrench, signals, states, limits, ports and own numbers, in groups", () => {
		const rows = blockRows(block('shaft'), regulating, point, null);
		expect(rows.filter((row) => row.depth === 0).map((row) => row.name)).toEqual([
			'wrench',
			'signals',
			'states',
			'limits',
			'ports',
			'Shaft'
		]);
		expect(rows.filter((row) => row.depth === 0).every((row) => row.holds)).toBe(true);
		expect(brief(rows.filter((row) => row.parent === 'states'))).toEqual([
			[1, 'speed', '0', '', 'rev/s']
		]);
		const [limit] = rows.filter((row) => row.parent === 'limits');
		expect([limit.name, limit.value, limit.note, limit.unit]).toEqual([
			'speed',
			'0',
			'0 .. 50',
			'rev/s'
		]);
		expect(limit.within).toEqual({ low: 0, high: 50, value: 0, live: null });
		expect(brief(rows.filter((row) => row.parent === 'ports'))).toEqual([
			[1, 'cmd', 'in · command', '', 'rev/s'],
			[1, 'speed', 'out · signal', '', 'rev/s'],
			[1, 'rate', 'out · signal', '', 'rev/s²']
		]);
		expect(brief(rows.filter((row) => row.parent === 'Shaft'))).toEqual([
			[1, 'command', 'cmd', '', ''],
			[1, 'time_constant', '0.1', '', 's'],
			[1, 'ramp', 'none', '', ''],
			[1, 'limits', '0, 50', '', 'rev/s']
		]);
	});

	it('have the tick beside the operating point where the controller reports it', () => {
		const at = step({ x: [...point.x.slice(0, -1), 12.5], parts: { shaft: [1, 0, 0, 0, 0, 0] } });
		const rows = blockRows(block('shaft'), regulating, point, at);
		expect(brief(rows.filter((row) => row.parent === 'wrench'))[0]).toEqual([
			1,
			'surge',
			'0',
			'1',
			'N'
		]);
		expect(rows.find((row) => row.id === 'states/speed')!.now).toBe('12.5');
		expect(rows.find((row) => row.id === 'limits/speed')!.within!.live).toBe(12.5);
	});

	it("put a nested record under its type's name, its unit beside its value, a matrix row by row", () => {
		const made: Block = {
			...block('body'),
			fields: [
				{ name: 'mass', value: 10, unit: 'kg' },
				{
					name: 'inertia',
					value: [
						[1, 0],
						[0, 1]
					],
					unit: 'kg·m²'
				},
				{ name: 'flap', value: null, unit: 'rad' },
				{
					name: 'mount',
					value: 'Mount',
					unit: null,
					fields: [{ name: 'travel', value: [-0.349066, 0.349066], unit: 'rad' }]
				}
			]
		};
		const rows = blockRows(made, regulating, null, null);
		const own = rows.filter((row) => row.id.startsWith('RigidBody/'));
		expect(brief(own)).toEqual([
			[1, 'mass', '10', '', 'kg'],
			[1, 'inertia', '[1, 0] [0, 1]', '', 'kg·m²'],
			[1, 'flap', 'none', '', ''],
			[1, 'mount', 'Mount', '', ''],
			[2, 'travel', '-20, 20', '', '°']
		]);
		expect(own.map((row) => row.holds)).toEqual([false, false, false, true, false]);
	});

	it("give a host's number its live knob's value, marked when it was turned", () => {
		const host: Block = {
			name: 'governor',
			role: 'host',
			type: 'MpcStrategy',
			parent: null,
			inputs: [],
			outputs: [],
			fields: [{ name: 'speed.slew', value: 5, unit: 'm/s²' }]
		};
		const row = (tuning: Record<string, number>) =>
			blockRows(host, regulating, null, step({ tuning })).find((r) => r.name === 'speed.slew')!;
		expect([row({ 'speed.slew': 5 }).now, row({ 'speed.slew': 5 }).changed]).toEqual(['5', false]);
		expect([row({ 'speed.slew': 2 }).now, row({ 'speed.slew': 2 }).changed]).toEqual(['2', true]);
		expect(row({}).now).toBe('');
	});
});

describe('the rows on show', () => {
	const rows = blockRows(
		{
			...block('body'),
			fields: [
				{ name: 'mount', value: 'Mount', unit: null, fields: [{ name: 'x', value: 1, unit: 'm' }] }
			]
		},
		regulating,
		null,
		null
	);
	const names = (toggled: string[]) => shownRows(rows, new Set(toggled)).map((row) => row.name);

	it('are every group open and every nested record shut, until one is toggled', () => {
		expect(names([])).toEqual(['RigidBody', 'mount']);
		expect(names(['RigidBody/mount'])).toEqual(['RigidBody', 'mount', 'x']);
		expect(names(['RigidBody'])).toEqual(['RigidBody']);
		expect(names(['RigidBody', 'RigidBody/mount'])).toEqual(['RigidBody']); // under what is shut
		expect(shownRows(rows, new Set()).map((row) => row.open)).toEqual([true, false]);
	});
});
