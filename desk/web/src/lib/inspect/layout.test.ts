import { readFileSync } from 'node:fs';
import type { Node } from '@xyflow/svelte';
import { describe, expect, it } from 'vitest';
import {
	frameId,
	HEADER,
	holders,
	layout,
	portY,
	ROW,
	shown,
	sizeOf,
	type RouteData
} from './layout';
import { parseText } from './parse';
import type { Block, Diagram, Port } from './types';

const tracking = parseText(
	readFileSync('src/lib/inspect/fixtures/sifly-tracking.json', 'utf8')
).diagram;
const CRAFT = 'sifly ROM';
const block = (name: string) => tracking.blocks.find((b) => b.name === name)!;

describe('a block', () => {
	it('is as tall as its port rows, inputs and outputs side by side', () => {
		const mpc = block('Tracking MPC');
		expect(mpc.inputs.length).toBe(5);
		expect(sizeOf(mpc).height).toBe(HEADER + ROW * 5 + 8);
		expect(portY(0)).toBe(HEADER + ROW / 2);
	});

	it('that holds others has one more row, which says how many: whatever its role', () => {
		const shaft = block('shaft');
		expect(sizeOf(shaft, 3).height).toBe(sizeOf(shaft).height + ROW);
		// a craft of no parts has no such row to make room for
		const craft = block(CRAFT);
		expect(sizeOf(craft).height).toBe(HEADER + 8);
		expect(sizeOf(craft, 14).height).toBe(HEADER + ROW + 8);
	});
});

describe('a block that holds others', () => {
	it('is the craft, and only it', () => {
		expect(holders(tracking)).toEqual([CRAFT]);
	});

	it('open, shows its blocks as they are', () => {
		const { blocks, connections } = shown(tracking, new Set());
		expect(blocks).toHaveLength(tracking.blocks.length);
		expect(connections).toHaveLength(tracking.connections.length);
	});

	it('shut, is one block with the ports its connections leave it by', () => {
		const { blocks, connections } = shown(tracking, new Set([CRAFT]));
		expect(blocks.map((b) => b.name)).toEqual([
			'setpoints',
			'measured state',
			'turn slew',
			'observer',
			'Tracking MPC',
			CRAFT
		]);
		const rom = blocks.at(-1)!;
		expect(rom.inputs.map((p) => [p.name, p.flow, p.unit])).toEqual([
			['disturbance.wrench', 'estimate', null],
			['elevator_P_cmd', 'command', 'rad'],
			['elevator_S_cmd', 'command', 'rad'],
			['shaft_cmd', 'command', 'rev/s']
		]);
		expect(rom.outputs).toEqual([]);
		const ends = new Set(
			blocks.flatMap((b) => [
				...b.inputs.map((p) => `in/${b.name}/${p.name}`),
				...b.outputs.map((p) => `out/${b.name}/${p.name}`)
			])
		);
		for (const c of connections) {
			expect(ends.has(`out/${c.source.block}/${c.source.port}`), JSON.stringify(c.source)).toBe(
				true
			);
			expect(ends.has(`in/${c.target.block}/${c.target.port}`), JSON.stringify(c.target)).toBe(
				true
			);
		}
		expect(connections.filter((c) => c.target.block === CRAFT)).toHaveLength(4);
		expect(connections.filter((c) => c.feedback)).toHaveLength(3);
	});
});

describe('a block inside a block inside a block', () => {
	const port = (name: string): Port => ({
		name,
		flow: 'command',
		carries: name,
		size: 1,
		unit: null
	});
	const made = (name: string, parent: string | null, inputs: string[] = []): Block => ({
		name,
		role: parent ? 'part' : 'mpc',
		type: 'Toy',
		parent,
		inputs: inputs.map(port),
		outputs: [],
		fields: []
	});
	// a flap in a foil in a boat, driven from outside
	const nested: Diagram = {
		blocks: [
			{ ...made('mpc', null), outputs: [port('cmd')] },
			{ ...made('boat', null), role: 'craft' },
			made('hull', 'boat'),
			made('foil', 'boat'),
			made('flap', 'foil', ['cmd'])
		],
		connections: [
			{
				source: { block: 'mpc', port: 'cmd' },
				target: { block: 'flap', port: 'cmd' },
				feedback: false
			}
		]
	};

	it('is hidden by whichever of them is shut, the outermost standing for it', () => {
		expect(holders(nested)).toEqual(['boat', 'foil']);
		for (const closed of [new Set(['boat', 'foil']), new Set(['boat'])]) {
			const { blocks, connections } = shown(nested, closed);
			expect(blocks.map((b) => b.name)).toEqual(['mpc', 'boat']);
			expect(blocks[1].inputs.map((p) => p.name)).toEqual(['cmd']);
			expect(connections.map((c) => c.target)).toEqual([{ block: 'boat', port: 'cmd' }]);
		}
		const inner = shown(nested, new Set(['foil']));
		expect(inner.blocks.map((b) => b.name)).toEqual(['mpc', 'boat', 'hull', 'foil']);
		expect(inner.connections.map((c) => c.target)).toEqual([{ block: 'foil', port: 'cmd' }]);
	});

	it('is laid out whatever is shut, a frame inside a frame when nothing is', async () => {
		for (const closed of [['boat', 'foil'], ['boat'], ['foil'], []]) {
			const { nodes, edges } = await layout(nested, new Set(closed));
			expect(edges, closed.join()).toHaveLength(1);
			expect(nodes.some((n) => n.id === 'flap')).toBe(closed.length === 0);
		}
		const { nodes } = await layout(nested, new Set());
		const parent = (id: string) => nodes.find((n) => n.id === id)!.parentId;
		expect(parent('flap')).toBe(frameId('foil'));
		expect(parent(frameId('foil'))).toBe(frameId('boat'));
	});
});

const absolute = (nodes: Node[]) => {
	const byId = new Map(nodes.map((n) => [n.id, n]));
	return (n: Node) => {
		const parent = n.parentId ? byId.get(n.parentId)! : null;
		return {
			x: n.position.x + (parent?.position.x ?? 0),
			y: n.position.y + (parent?.position.y ?? 0),
			width: n.width!,
			height: n.height!
		};
	};
};

const overlapping = (nodes: Node[]) => {
	const at = absolute(nodes);
	const drawn = nodes.filter((n) => n.type === 'block');
	const pairs: string[] = [];
	for (const a of drawn)
		for (const b of drawn) {
			if (a.id >= b.id) continue;
			const [p, q] = [at(a), at(b)];
			if (
				!(
					p.x + p.width <= q.x ||
					q.x + q.width <= p.x ||
					p.y + p.height <= q.y ||
					q.y + q.height <= p.y
				)
			)
				pairs.push(`${a.id} / ${b.id}`);
		}
	return pairs;
};

describe.each([
	['the craft shut', new Set([CRAFT])],
	['the craft open', new Set<string>()]
])('the layout, %s', (_, closed) => {
	it('places every block clear of the others', async () => {
		const { nodes } = await layout(tracking, closed);
		expect(overlapping(nodes)).toEqual([]);
	});

	it('routes every wire at right angles from its output to its input', async () => {
		const { nodes, edges } = await layout(tracking, closed);
		const at = absolute(nodes);
		const byId = new Map(nodes.map((n) => [n.id, n]));
		expect(edges.length).toBeGreaterThan(0);
		for (const edge of edges) {
			const { points, carries } = edge.data as RouteData;
			expect(carries.length, edge.id).toBeGreaterThan(0);
			expect(points.length, edge.id).toBeGreaterThanOrEqual(2);
			for (let i = 1; i < points.length; i++)
				expect(
					points[i].x === points[i - 1].x || points[i].y === points[i - 1].y,
					`${edge.id} corner ${i}`
				).toBe(true);
			const source = at(byId.get(edge.source)!);
			const target = at(byId.get(edge.target)!);
			// leaves by the right side and enters by the left one (a port is 1 px wide)
			expect(Math.abs(points[0].x - (source.x + source.width))).toBeLessThanOrEqual(1);
			expect(Math.abs(points.at(-1)!.x - target.x)).toBeLessThanOrEqual(1);
			expect(points[0].y).toBeGreaterThan(source.y);
			expect(points[0].y).toBeLessThan(source.y + source.height);
		}
	});

	it('reads left to right, the commands told back to the observer not pushing it after the MPC', async () => {
		const { nodes } = await layout(tracking, closed);
		const at = absolute(nodes);
		const x = (id: string) => at(nodes.find((n) => n.id === id)!).x;
		expect(x('setpoints')).toBeLessThan(x('Tracking MPC'));
		expect(x('observer')).toBeLessThan(x('Tracking MPC'));
		expect(x('Tracking MPC')).toBeLessThan(x(closed.size ? CRAFT : frameId(CRAFT)));
	});
});

describe('a wire', () => {
	it('names what it carries, so every wire of one signal is found together', async () => {
		const { edges } = await layout(tracking, new Set());
		const carrying = (name: string) => edges.filter((e) => (e.data as RouteData).carries === name);
		// the elevator's command goes to its servo and back to the observer
		expect(
			carrying('elevator_P_cmd')
				.map((e) => e.target)
				.sort()
		).toEqual(['elevator_P', 'observer']);
		// the main foil's circulation reaches the three elevators behind it
		expect(
			carrying('Main.circulation')
				.map((e) => e.target)
				.sort()
		).toEqual(['ElevC', 'ElevP', 'ElevS']);
	});
});

describe('what the application wraps around the MPC', () => {
	const mpc = parseText(readFileSync('src/lib/inspect/fixtures/sifly-mpc.json', 'utf8')).diagram;

	it('sits between the setpoints and the MPC, clear of everything, craft open or shut', async () => {
		for (const closed of [new Set([CRAFT]), new Set<string>()]) {
			const { nodes } = await layout(mpc, closed);
			expect(overlapping(nodes)).toEqual([]);
			const at = absolute(nodes);
			const x = (id: string) => at(nodes.find((n) => n.id === id)!).x;
			expect(x('setpoints')).toBeLessThan(x('reference governor'));
			expect(x('reference governor')).toBeLessThan(x('speed loop'));
			expect(x('reference governor')).toBeLessThan(x('Regulating MPC'));
		}
	});

	it('drives the held shaft: a port of the craft when it is shut, of the shaft when open', async () => {
		const shut = shown(mpc, new Set([CRAFT]));
		expect(shut.blocks.at(-1)!.inputs.map((p) => p.name)).toContain('shaft.speed');
		expect(
			shut.connections.some((c) => c.source.block === 'speed loop' && c.target.block === CRAFT)
		).toBe(true);
		const { edges } = await layout(mpc, new Set());
		const driven = edges.find((e) => e.source === 'speed loop' && e.target === 'shaft')!;
		expect((driven.data as RouteData).carries).toBe('shaft.speed');
	});
});

describe('the craft open', () => {
	it('is a frame around its parts, the frame before them', async () => {
		const { nodes } = await layout(tracking, new Set());
		const frame = nodes.find((n) => n.id === frameId(CRAFT))!;
		const parts = nodes.filter((n) => n.parentId === frame.id);
		expect(frame.type).toBe('frame');
		expect(parts).toHaveLength(13);
		for (const part of parts) {
			expect(part.position.x).toBeGreaterThanOrEqual(0);
			expect(part.position.x + part.width!).toBeLessThanOrEqual(frame.width!);
			expect(part.position.y + part.height!).toBeLessThanOrEqual(frame.height!);
		}
		expect(nodes.indexOf(frame)).toBeLessThan(Math.min(...parts.map((p) => nodes.indexOf(p))));
	});

	it('spaces its parts as the blocks outside it: 90 px from one layer to the next', async () => {
		const { nodes, edges } = await layout(tracking, new Set());
		const byId = new Map(nodes.map((n) => [n.id, n]));
		const within = edges
			.map((e) => [byId.get(e.source)!, byId.get(e.target)!])
			.filter(([from, to]) => from.parentId === frameId(CRAFT) && to.parentId === from.parentId)
			// the elevators wake each other (a loop with no feedback mark): ELK turns one wire of a
			// loop back, and a wire that runs backwards has no layer gap to measure
			.filter(([from, to]) => to.position.x > from.position.x);
		expect(within.length).toBeGreaterThan(10);
		for (const [from, to] of within)
			expect(
				to.position.x - (from.position.x + from.width!),
				`${from.id} > ${to.id}`
			).toBeGreaterThanOrEqual(90);
	});
});
