import { describe, expect, it } from 'vitest';
import {
	bar,
	columns,
	difference,
	floorOf,
	ofStep,
	quiet,
	scales,
	views,
	type Wrenches
} from './forces';

const design: Wrenches = {
	parts: [
		{ name: 'body', wrench: [-8, 0, 360, 0, -4, 0] },
		{ name: 'Main', wrench: [-16, 0, -456, 0, -90, 0] },
		{ name: 'shaft', wrench: [0, 0, 0, 0, 0, 0] }
	],
	coriolis: [0, -40, 0, 0, 0, 2],
	total: [-24, -40, -96, 0, -94, 2]
};

describe("a tick's wrenches", () => {
	it('are the parts as the step lists them, their total with the Coriolis one', () => {
		const now = ofStep({ body: [-8, 0, 363, 0, -4, 0], Main: [-16, 0, -456, 0, -91, 0] }, [
			...design.coriolis
		])!;
		expect(now.parts.map((part) => part.name)).toEqual(['body', 'Main']);
		expect(now.total).toEqual([-24, -40, -93, 0, -95, 2]);
	});

	it('are none from a controller that reports no parts', () => {
		expect(ofStep({}, [0, 0, 0, 0, 0, 0])).toBeNull();
	});
});

describe('what a Forces table can show', () => {
	const now = ofStep(
		{ body: [-3, 0, 360, 0, -4, 0], Main: [-16, 0, -450, 0, -90, 0], shaft: [0, 0, 0, 0, 0, 0] },
		[0, -40, 0, 0, 0, 0]
	)!;

	it('is the tick first, the operating point, and their difference when the parts are the same', () => {
		expect(views(now, design)).toEqual(['now', 'design', 'difference']);
		expect(views(null, design)).toEqual(['design']);
		expect(views(now, null)).toEqual(['now']);
		expect(views(null, null)).toEqual([]);
		const other = ofStep({ body: [0, 0, 0, 0, 0, 0] }, [0, 0, 0, 0, 0, 0])!;
		expect(views(other, design)).toEqual(['now', 'design']);
	});

	it('the difference is the tick less the operating point, entry by entry', () => {
		const changed = difference(now, design)!;
		expect(changed.parts.map((part) => part.wrench)).toEqual([
			[5, 0, 0, 0, 0, 0],
			[0, 0, 6, 0, 0, 0],
			[0, 0, 0, 0, 0, 0]
		]);
		expect(changed.coriolis).toEqual([0, 0, 0, 0, 0, -2]);
		expect(changed.total).toEqual([5, 0, 6, 0, 0, -2]);
		const reordered = { ...design, parts: [...design.parts].reverse() };
		expect(difference(now, reordered)).toBeNull();
	});
});

describe('how a Forces table is drawn', () => {
	it('scales each axis by its largest entry, the Coriolis one included', () => {
		expect(scales(design)).toEqual([16, 40, 456, 0, 90, 2]);
		expect(floorOf(design)).toBeCloseTo(456e-6);
	});

	it('has six columns where they fit, else the forces or the moments', () => {
		expect(columns(480, 'moments')).toEqual([0, 1, 2, 3, 4, 5]);
		expect(columns(340, 'forces')).toEqual([0, 1, 2, 3, 4, 5]);
		expect(columns(339, 'forces')).toEqual([0, 1, 2]);
		expect(columns(270, 'moments')).toEqual([3, 4, 5]);
		expect(columns(0, 'moments')).toEqual([0, 1, 2, 3, 4, 5]); // not measured yet
	});

	it('folds the parts that add nothing', () => {
		expect(quiet(design, floorOf(design))).toEqual(['shaft']);
		const noisy = { ...design, parts: [{ name: 'servo', wrench: [1e-5, 0, 0, 0, 0, 0] }] };
		expect(quiet(noisy, floorOf(design))).toEqual(['servo']);
	});

	it("draws a cell's bar from the middle: right when positive, left when negative, half at most", () => {
		expect(bar(456, 456, 1e-3)).toEqual({ left: 50, width: 50 });
		expect(bar(-456, 456, 1e-3)).toEqual({ left: 0, width: 50 });
		expect(bar(-114, 456, 1e-3)).toEqual({ left: 37.5, width: 12.5 });
		expect(bar(1e-4, 456, 1e-3)).toEqual({ left: 50, width: 0 }); // noise
		expect(bar(3, 0, 0)).toEqual({ left: 50, width: 0 });
		expect(bar(-96, 16, 1e-3)).toEqual({ left: 0, width: 50 }); // a total past its parts
	});
});
