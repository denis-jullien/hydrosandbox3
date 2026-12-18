// The Forces table's numbers: each part's wrench on the craft, the rigid body's own Coriolis
// wrench, their total, as the controller's model has them at a tick or the document at an operating
// point; and what the table is drawn from, whichever of the two (or their difference) is on show.

import { AXES, type Breakdown } from './types';

export type Signal = Breakdown['parts'][number]['signals'][number];

/** Each part's wrench (six numbers, `AXES` order), the rigid body's own, and the net wrench. */
export interface Wrenches {
	parts: { name: string; wrench: number[]; signals?: Signal[] }[];
	coriolis: number[];
	total: number[];
}

/** What a Forces table shows: the tick's, the operating point's, or the first less the second. */
export const VIEWS = ['now', 'design', 'difference'] as const;
export type View = (typeof VIEWS)[number];

/** A tick's wrenches: the parts as the step lists them, the total their sum with the Coriolis one. */
export function ofStep(parts: Record<string, number[]>, coriolis: number[]): Wrenches | null {
	const listed = Object.entries(parts).map(([name, wrench]) => ({ name, wrench }));
	if (!listed.length) return null;
	const total = AXES.map((_, i) => listed.reduce((sum, part) => sum + part.wrench[i], coriolis[i]));
	return { parts: listed, coriolis, total };
}

const less = (a: number[], b: number[]): number[] => a.map((value, i) => value - b[i]);

/** `now` less `design`, part by part; none when they are not of the same parts in the same order. */
export function difference(now: Wrenches, design: Wrenches): Wrenches | null {
	if (
		now.parts.length !== design.parts.length ||
		now.parts.some((part, i) => part.name !== design.parts[i].name)
	)
		return null;
	return {
		parts: now.parts.map((part, i) => ({
			name: part.name,
			wrench: less(part.wrench, design.parts[i].wrench)
		})),
		coriolis: less(now.coriolis, design.coriolis),
		total: less(now.total, design.total)
	};
}

/** The views there is something to show for, in `VIEWS` order. */
export function views(now: Wrenches | null, design: Wrenches | null): View[] {
	return VIEWS.filter((view) =>
		view === 'now'
			? now !== null
			: view === 'design'
				? design !== null
				: now !== null && design !== null && difference(now, design) !== null
	);
}

/** The two halves of a wrench, as a pane too narrow for six columns shows one at a time. */
export const HALVES = ['forces', 'moments'] as const;
export type Half = (typeof HALVES)[number];
/** Six columns of numbers and the parts' names need this much, px. */
export const SIX_COLUMNS = 340;

/** The axes a table `width` px wide has columns for: all six, or the `half` asked when that is too
 *  narrow. A width not yet measured (0) is taken as wide enough. */
export function columns(width: number, half: Half): number[] {
	if (width === 0 || width >= SIX_COLUMNS) return [0, 1, 2, 3, 4, 5];
	return half === 'forces' ? [0, 1, 2] : [3, 4, 5];
}

/** Per axis, the largest size of a part's entry or the Coriolis one: what a cell's bar is a share of. */
export function scales(shown: Wrenches): number[] {
	return AXES.map((_, i) =>
		Math.max(Math.abs(shown.coriolis[i]), ...shown.parts.map((part) => Math.abs(part.wrench[i])))
	);
}

/** Below this an entry is noise next to the largest one, and is written 0. */
export function floorOf(shown: Wrenches): number {
	return 1e-6 * Math.max(1, ...scales(shown));
}

/** The parts that add nothing: every entry of their wrench within `floor`. */
export function quiet(shown: Wrenches, floor: number): string[] {
	return shown.parts
		.filter((part) => part.wrench.every((value) => Math.abs(value) <= floor))
		.map((part) => part.name);
}

/**
 * A cell's bar, as shares of the cell's width: from its middle, to the right for a positive entry
 * and to the left for a negative one, half the cell for the largest of its axis. None for noise.
 */
export function bar(value: number, scale: number, floor: number): { left: number; width: number } {
	if (Math.abs(value) <= floor || scale <= 0) return { left: 50, width: 0 };
	const width = Math.min(50, (50 * Math.abs(value)) / scale); // a total may pass its parts
	return { left: value < 0 ? 50 - width : 50, width };
}
