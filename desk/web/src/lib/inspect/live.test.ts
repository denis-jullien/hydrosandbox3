import { readFileSync } from 'node:fs';
import { get } from 'svelte/store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// the topics as the ROS connection would hand them: who watches, and what they are told
const watched = vi.hoisted(
	() =>
		[] as { match: (topic: string) => boolean; tell: (topic: string, message: unknown) => void }[]
);
vi.mock('$lib/ros/topics', () => ({
	watchTopics: (
		match: (topic: string) => boolean,
		tell: (topic: string, message: unknown) => void
	) => {
		const entry = { match, tell };
		watched.push(entry);
		return () => watched.splice(watched.indexOf(entry), 1);
	}
}));

import {
	openFailure,
	openText,
	runningDocument,
	showRunning,
	shownDocument
} from './documentStore';
import { freeze, frozen, live, snapshot, watchDocument, watchSteps } from './live';
import { DOCUMENT_TOPIC, history, latestStep, STEP_TOPIC, type Step } from './stepStore';
import { step as made } from './testing/steps';

const text = (name: string) => readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8');
const RUNNING = JSON.parse(text('document-regulating')).id as string;

const step = (over: Partial<Step> = {}): Step =>
	made({ document: RUNNING, x: [0, 0, -0.2], u: [27.5], ...over });
// as @foxglove/rosmsg2-serialization decodes a ControllerStep
const message = (over: Record<string, unknown> = {}) => ({
	header: { stamp: { sec: 12, nanosec: 500_000_000 }, frame_id: '' },
	epoch: 7n,
	step: 240n,
	document: RUNNING,
	no_command: '',
	x: Float64Array.from([0, 0, -0.2]),
	u: Float64Array.from([27.5]),
	source: 'plan',
	status: 0,
	accepted: true,
	observer: '',
	solve_time: 0.004,
	check_names: [],
	checks: new Float64Array(),
	command_names: [],
	command: new Float64Array(),
	solved: new Float64Array(),
	setpoint_names: [],
	setpoint: new Float64Array(),
	reference_names: [],
	reference: new Float64Array(),
	trim_names: [],
	trim: new Float64Array(),
	disturbance: { force: { x: 0, y: 0, z: 0 }, torque: { x: 0, y: 0, z: 0 } },
	tuning_names: [],
	tuning: new Float64Array(),
	part_names: ['body'],
	part_surge: Float64Array.from([-8]),
	part_sway: Float64Array.from([0]),
	part_heave: Float64Array.from([363]),
	part_roll: Float64Array.from([0]),
	part_pitch: Float64Array.from([-4.1]),
	part_yaw: Float64Array.from([0]),
	coriolis: { force: { x: 0, y: 0, z: 0 }, torque: { x: 0, y: 0, z: 0 } },
	...over
});

const arrived = (latest: Step) => latestStep.set({ step: latest, at: Date.now() });
/** A pane on show: the document watched, then the steps; returns the release of both. */
const both = () => {
	const releases = [watchDocument(), watchSteps()];
	return () => releases.forEach((release) => release());
};
let stop: () => void;

beforeEach(() => {
	shownDocument.set(null);
	runningDocument.set(null);
	openFailure.set('');
	latestStep.set(null);
	history.set([]);
	frozen.set(null);
	stop = live.subscribe(() => {}); // a pane on show
});
afterEach(() => {
	stop();
	vi.unstubAllGlobals();
	vi.restoreAllMocks();
});

describe('the running controller', () => {
	it('is watched on each of its two topics once, however many panes ask, until the last lets go', () => {
		for (const [watch, topic] of [
			[watchDocument, DOCUMENT_TOPIC],
			[watchSteps, STEP_TOPIC]
		] as const) {
			const first = watch();
			const second = watch();
			expect(watched.map((w) => [DOCUMENT_TOPIC, STEP_TOPIC].filter(w.match))).toEqual([[topic]]);
			first();
			first(); // a release counts once
			expect(watched).toHaveLength(1);
			second();
			expect(watched).toHaveLength(0);
		}
	});

	it('has its document watched by a pane not yet shown: it is sent once, when the channel is first taken', () => {
		// a pane mounted and hidden watches the document and no step
		const mounted = watchDocument();
		expect(watched.map((w) => w.match(STEP_TOPIC))).toEqual([false]);
		watched[0].tell(DOCUMENT_TOPIC, { data: text('document-regulating') });
		// shown later, it has the document, though nothing sends it again
		const shown = watchSteps();
		expect(get(shownDocument)?.document.id).toBe(RUNNING);
		shown();
		mounted();
	});

	it('gives its document and its steps, a step that is none dropped and the next one read', () => {
		const frames: (() => void)[] = [];
		vi.stubGlobal('requestAnimationFrame', (flush: () => void) => frames.push(flush));
		const warned = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const release = both();
		const [documents, steps] = watched;
		documents.tell(DOCUMENT_TOPIC, { data: text('document-regulating') });
		expect(get(shownDocument)?.document.id).toBe(RUNNING);

		steps.tell(STEP_TOPIC, message({ step: 1n }));
		expect(() =>
			steps.tell(STEP_TOPIC, message({ step: 2n, part_names: ['body', 'Main'] }))
		).not.toThrow();
		expect(warned).toHaveBeenCalledWith(
			'/fcs/controller/step: a step is dropped, part_surge has 1 values for 2 parts'
		);
		steps.tell(
			STEP_TOPIC,
			message({ step: 3n, header: { stamp: { sec: 12, nanosec: 550_000_000 } } })
		);
		frames.shift()!();
		expect(get(history).map((kept) => kept.step)).toEqual([1, 3]);
		expect(get(live)).toMatchObject({ standing: { kind: 'live' }, step: { step: 3 }, held: false });
		release();
	});
});

describe('the step on show', () => {
	/** The running controller's document on show, as its topic gives it; returns the release. */
	const watching = () => {
		const release = both();
		watched[0].tell(DOCUMENT_TOPIC, { data: text('document-regulating') });
		return release;
	};

	it("is the latest of the document on show, and none of another document's", () => {
		const release = watching();
		arrived(step());
		expect(get(live)).toMatchObject({
			standing: { kind: 'live' },
			step: { step: 240 },
			held: false
		});
		arrived(step({ document: 'another' }));
		expect(get(live)).toMatchObject({ standing: { kind: 'other' }, step: null, held: false });
		release();
	});

	it('is the tick the view is held on, while the steps go on from it', () => {
		const release = watching();
		const held = step({ step: 240, time: 12.5 });
		arrived(held);
		freeze(held);
		arrived(step({ step: 260, time: 13.5 }));
		expect(get(live)).toMatchObject({ step: { step: 240 }, held: true });
		freeze(null); // Resume
		expect(get(live)).toMatchObject({ step: { step: 260 }, held: false });
		release();
	});

	it.each([
		['another epoch', { epoch: 8, time: 0.05 }],
		['another document', { document: 'another' }],
		['time going back in its epoch: a simulation reset', { step: 3, time: 0.15 }]
	])('lets a held tick go on %s', (_, over) => {
		const release = watching();
		const held = step({ step: 240, time: 12.5 });
		arrived(held);
		freeze(held);
		expect(get(live).held).toBe(true);
		const next = step(over);
		arrived(next);
		expect(get(live).held).toBe(false);
		expect(get(live).step).toBe(next.document === RUNNING ? next : null);
		expect(get(frozen)).toBeNull();
		release();
	});

	it('does not take back a tick it let go: a file opened, then the running controller again', () => {
		const release = watching();
		const held = step({ step: 240, time: 12.5 });
		arrived(held);
		freeze(held);
		openText(text('document-craft'), 'toy.json');
		expect(get(live)).toMatchObject({ standing: { kind: 'other' }, step: null, held: false });
		arrived(step({ step: 260, time: 13.5 }));
		showRunning();
		expect(get(live)).toMatchObject({ step: { step: 260 }, held: false });
		release();
	});

	it('saves as a snapshot: the state and controls the model was given, named by time and step', () => {
		expect(JSON.parse(snapshot(step()))).toEqual({
			document: RUNNING,
			label: 't 12.50 s, step 240',
			epoch: 7,
			step: 240,
			time: 12.5,
			x: [0, 0, -0.2],
			u: [27.5]
		});
	});
});
