// From a document's diagram to placed Svelte Flow nodes and routed edges.
//
// A block's size follows from its rows alone (fixed row heights, a monospace font), so ELK places
// everything before anything is drawn, each port at its row, and routes every wire around the
// blocks. A block that holds others (a craft) is either open, a frame around them, or closed, one
// block with the ports its connections leave it by.

import type { Edge, Node } from '@xyflow/svelte';
import { LIVE_FLOWS } from './stepStore';
import type { Block, BlockRole, Connection, Diagram, End, Flow, Port } from './types';

// px, as BlockNode.svelte draws them
export const HEADER = 34;
export const ROW = 22;
export const PADDING = 8;
export const CHARACTER = 7.3; // 12 px monospace
/** Characters kept beside a port for its live value (a command, a setpoint): shown or not, the
 *  block is as wide, so a value never moves anything. */
export const SLOT = 8;
const MIN_WIDTH = 170;
const FRAME_TITLE = 36;

export interface Size {
	width: number;
	height: number;
}

/**
 * A block as it is drawn: its name and type, then a row per port, inputs left and outputs right,
 * and for one that `holds` blocks a row that says how many.
 */
export function sizeOf(block: Block, holds = 0): Size {
	const rows = Math.max(block.inputs.length, block.outputs.length) + (holds ? 1 : 0);
	const lines = [block.name.length + block.type.length + 4];
	const wide = (port?: Port) =>
		port ? port.name.length + (LIVE_FLOWS.has(port.flow) ? SLOT + 1 : 0) : 0;
	for (let i = 0; i < rows; i++) lines.push(wide(block.inputs[i]) + wide(block.outputs[i]) + 4);
	return {
		width: Math.max(MIN_WIDTH, Math.ceil(CHARACTER * Math.max(...lines)) + 2 * PADDING + 12),
		height: HEADER + ROW * rows + PADDING
	};
}

/** The y of a block's i-th port row, from the block's top. */
export const portY = (i: number) => HEADER + ROW * (i + 0.5);

export const frameId = (name: string) => `frame:${name}`;
const handle = (direction: 'in' | 'out', port: string) => `${direction}:${port}`;

/**
 * The diagram as it is shown with the blocks in `closed` shut: a shut block stands for the blocks
 * inside it, with the ports their connections leave it by — under the port's own name, or
 * `<block>.<port>` for an output (a bare signal name) and for two inner ports of one name.
 */
export function shown(
	diagram: Diagram,
	closed: ReadonlySet<string>
): { blocks: Block[]; connections: Connection[] } {
	const parentOf = new Map(diagram.blocks.map((b) => [b.name, b.parent]));
	/** The shut block that stands for `block`, the outermost of those it is inside; null when shown. */
	const shut = (block: string) => {
		let holder: string | null = null;
		for (let up = parentOf.get(block); up != null; up = parentOf.get(up))
			if (closed.has(up)) holder = up;
		return holder;
	};
	const ports = new Map<string, Port>();
	const outputs = new Set<string>();
	for (const b of diagram.blocks) {
		for (const p of b.inputs) ports.set(`in/${b.name}/${p.name}`, p);
		for (const p of b.outputs) {
			ports.set(`out/${b.name}/${p.name}`, p);
			outputs.add(`${b.name}/${p.name}`);
		}
	}
	const crossing = diagram.connections.filter((c) => shut(c.source.block) !== shut(c.target.block));
	const sharing = new Map<string, Set<string>>();
	for (const c of crossing)
		for (const end of [c.source, c.target]) {
			const holder = shut(end.block);
			if (holder == null) continue;
			const key = `${holder}/${end.port}`;
			sharing.set(key, (sharing.get(key) ?? new Set()).add(end.block));
		}
	const exposed = (end: End, holder: string) =>
		sharing.get(`${holder}/${end.port}`)!.size > 1 || outputs.has(`${end.block}/${end.port}`)
			? `${end.block}.${end.port}`
			: end.port;

	const sides = new Map<string, { inputs: Map<string, Port>; outputs: Map<string, Port> }>();
	const side = (holder: string) => {
		if (!sides.has(holder)) sides.set(holder, { inputs: new Map(), outputs: new Map() });
		return sides.get(holder)!;
	};
	const connections: Connection[] = [];
	const seen = new Set<string>();
	for (const c of diagram.connections) {
		const [from, to] = [shut(c.source.block), shut(c.target.block)];
		if (from != null && from === to) continue; // inside a shut block
		let { source, target } = c;
		if (from != null) {
			const name = exposed(c.source, from);
			side(from).outputs.set(name, {
				...ports.get(`out/${c.source.block}/${c.source.port}`)!,
				name
			});
			source = { block: from, port: name };
		}
		if (to != null) {
			const name = exposed(c.target, to);
			side(to).inputs.set(name, { ...ports.get(`in/${c.target.block}/${c.target.port}`)!, name });
			target = { block: to, port: name };
		}
		const key = `${source.block}/${source.port}>${target.block}/${target.port}`;
		if (seen.has(key)) continue;
		seen.add(key);
		connections.push({ source, target, feedback: c.feedback });
	}
	const blocks = diagram.blocks
		.filter((b) => shut(b.name) == null)
		.map((b) =>
			closed.has(b.name)
				? {
						...b,
						inputs: [...(sides.get(b.name)?.inputs.values() ?? [])],
						outputs: [...(sides.get(b.name)?.outputs.values() ?? [])]
					}
				: b
		);
	return { blocks, connections };
}

/** The blocks that hold others: what can be opened and shut. */
export const holders = (diagram: Diagram): string[] => [
	...new Set(diagram.blocks.map((b) => b.parent).filter((p): p is string => p != null))
];

// px between blocks and wires. ELK reads them on the node whose blocks they space: on the root and on
// every frame, not on the root for all.
const SPACING = {
	'elk.layered.spacing.nodeNodeBetweenLayers': '90',
	'elk.spacing.nodeNode': '28',
	'elk.spacing.edgeNode': '18',
	'elk.spacing.edgeEdge': '10',
	'elk.layered.spacing.edgeNodeBetweenLayers': '24',
	'elk.layered.spacing.edgeEdgeBetweenLayers': '10'
};

export interface BlockData extends Record<string, unknown> {
	block: Block;
	/** For a block that holds others: how many. */
	holds: number;
}
export interface FrameData extends Record<string, unknown> {
	name: string;
}
export interface RouteData extends Record<string, unknown> {
	/** The wire's corners, in the flow's coordinates. */
	points: { x: number; y: number }[];
	flow: Flow;
	/** What the wire carries: every wire and port of that name and flow is one signal. */
	carries: string;
	feedback: boolean;
}

/** Placed nodes and routed edges: ELK's layered layout, left to right, wires at right angles. */
export async function layout(
	diagram: Diagram,
	closed: ReadonlySet<string>
): Promise<{ nodes: Node[]; edges: Edge[] }> {
	const { default: ELK } = await import('elkjs/lib/elk.bundled.js'); // loaded when a diagram is first shown
	const { blocks, connections } = shown(diagram, closed);
	const inside = new Map<string, Block[]>();
	for (const b of blocks)
		if (b.parent != null) inside.set(b.parent, [...(inside.get(b.parent) ?? []), b]);
	const count = (name: string) => diagram.blocks.filter((b) => b.parent === name).length;

	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	const elkNode = (b: Block): any => {
		const children = inside.get(b.name);
		if (children)
			return {
				id: frameId(b.name),
				layoutOptions: {
					...SPACING,
					'elk.padding': `[top=${FRAME_TITLE + 12},left=16,bottom=16,right=16]`
				},
				children: children.map(elkNode)
			};
		const { width, height } = sizeOf(b, count(b.name));
		return {
			id: b.name,
			width,
			height,
			layoutOptions: { 'elk.portConstraints': 'FIXED_POS' },
			ports: [
				...b.inputs.map((p, i) => ({
					id: `${b.name}/${handle('in', p.name)}`,
					x: 0,
					y: portY(i),
					width: 1,
					height: 1
				})),
				...b.outputs.map((p, i) => ({
					id: `${b.name}/${handle('out', p.name)}`,
					x: width,
					y: portY(i),
					width: 1,
					height: 1
				}))
			]
		};
	};
	const graph = {
		id: 'root',
		layoutOptions: {
			'elk.algorithm': 'layered',
			'elk.direction': 'RIGHT',
			'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
			'elk.edgeRouting': 'ORTHOGONAL',
			'org.eclipse.elk.json.edgeCoords': 'ROOT',
			// the blocks come in the order the signal flows: a wire against it is the one that closes a loop
			'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER',
			'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
			...SPACING
		},
		children: blocks.filter((b) => b.parent == null).map(elkNode),
		edges: connections.map((c, i) => ({
			id: `e${i}`,
			sources: [`${c.source.block}/${handle('out', c.source.port)}`],
			targets: [`${c.target.block}/${handle('in', c.target.port)}`]
		}))
	};
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	const placed: any = await new ELK().layout(graph as any);

	const byName = new Map(blocks.map((b) => [b.name, b]));
	const nodes: Node[] = [];
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	const place = (child: any, parent?: string) => {
		const framed = child.id.startsWith('frame:');
		nodes.push({
			id: child.id,
			type: framed ? 'frame' : 'block',
			position: { x: child.x, y: child.y },
			width: child.width,
			height: child.height,
			data: framed
				? ({ name: child.id.slice(6) } satisfies FrameData)
				: ({ block: byName.get(child.id)!, holds: count(child.id) } satisfies BlockData),
			...(parent ? { parentId: parent, extent: 'parent' as const } : {})
		});
		for (const inner of framed ? (child.children ?? []) : []) place(inner, child.id);
	};
	for (const child of placed.children ?? []) place(child);

	const output = new Map(
		blocks.flatMap((b) => b.outputs.map((p) => [`${b.name}/${p.name}`, p] as const))
	);
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	const routes = new Map<string, any>(
		(placed.edges ?? []).map((e: any) => [e.id, e.sections?.[0]])
	);
	const edges: Edge[] = connections.map((c, i) => {
		const section = routes.get(`e${i}`);
		return {
			id: `e${i}`,
			type: 'route',
			source: c.source.block,
			sourceHandle: handle('out', c.source.port),
			target: c.target.block,
			targetHandle: handle('in', c.target.port),
			data: {
				points: section
					? [section.startPoint, ...(section.bendPoints ?? []), section.endPoint]
					: [],
				flow: output.get(`${c.source.block}/${c.source.port}`)!.flow,
				carries: output.get(`${c.source.block}/${c.source.port}`)!.carries,
				feedback: c.feedback
			} satisfies RouteData
		};
	});
	return { nodes, edges };
}

// One colour per kind of signal and of block, each also said in words where it is shown: the theme's
// (Tailwind's palette, as the CSS variables it writes for the names found here).
const FLOWS: Record<Flow, string> = {
	command: 'var(--color-orange-700)',
	setpoint: 'var(--color-green-700)',
	reference: 'var(--color-lime-700)',
	state: 'var(--color-slate-500)',
	estimate: 'var(--color-violet-700)',
	signal: 'var(--color-cyan-700)'
};
const ROLES: Record<BlockRole, string> = {
	mpc: 'var(--color-amber-800)',
	observer: 'var(--color-violet-800)',
	setpoints: 'var(--color-green-800)',
	sensors: 'var(--color-slate-600)',
	craft: 'var(--color-blue-800)',
	part: 'var(--color-slate-700)',
	host: 'var(--color-rose-800)'
};

export const flowColour = (flow: Flow) => FLOWS[flow];
export const roleColour = (role: BlockRole) => ROLES[role];
