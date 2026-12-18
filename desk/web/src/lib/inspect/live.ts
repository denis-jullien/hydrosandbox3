// The running controller in the view: its document watched from the start, its steps while a pane
// is visible,
// and what of the latest step applies to the document on show.

import { derived, readable, writable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { received, shownDocument } from './documentStore';
import {
	decodeStep,
	DOCUMENT_TOPIC,
	latestStep,
	NotAStep,
	standing,
	STEP_TOPIC,
	stepIntake,
	type Standing,
	type Step
} from './stepStore';

/** `start` run for as long as someone asks: at the first to ask, its stop at the last to let go. */
function shared(start: () => () => void): () => () => void {
	let users = 0;
	let stop: (() => void) | null = null;
	return () => {
		if (users++ === 0) stop = start();
		let released = false;
		return () => {
			if (released) return;
			released = true;
			if (--users === 0) {
				stop?.();
				stop = null;
			}
		};
	};
}

/**
 * Watches the controller's document for as long as someone asks: a pane, from the moment it is
 * mounted, shown or not. The document is latched, sent once to a subscription when it is made, and
 * the connection makes one per channel for all its watchers: a pane that began to watch when it was
 * first shown, after another watcher (the plots watch every topic) had the channel, was never sent
 * it. One message per controller: it costs nothing to keep. Returns the release.
 */
export const watchDocument = shared(() =>
	watchTopics(
		(topic) => topic === DOCUMENT_TOPIC,
		(_topic, message: { data: string }) => received(message.data)
	)
);

/**
 * Watches the controller's steps for as long as someone asks (the panes, while visible: a hidden
 * pane is sent no step). Returns the release.
 */
export const watchSteps = shared(() => {
	const take = stepIntake();
	return watchTopics(
		(topic) => topic === STEP_TOPIC,
		(_topic, message) => {
			try {
				take(decodeStep(message));
			} catch (error) {
				if (!(error instanceof NotAStep)) throw error;
				console.warn(`${STEP_TOPIC}: a step is dropped, ${error.message}`);
			}
		}
	);
});

/** The wall clock, each second: how long the steps have been silent. */
const clock = readable(Date.now(), (set) => {
	const timer = setInterval(() => set(Date.now()), 1000);
	return () => clearInterval(timer);
});

/** The tick the view is held on (a click on the history strip), instead of the latest. */
export const frozen = writable<Step | null>(null);

/** Holds the view on `step`; null follows the controller again. */
export const freeze = (step: Step | null) => frozen.set(step);

/**
 * How the document on show stands to the controller, and the step to show when it is its own: the
 * one the view is held on, else the latest. A held step the controller's steps no longer follow
 * (another epoch or document, a time before it: a simulation reset; nothing of the document on
 * show) is let go for good: it does not come back with the document it was of.
 */
export const live = derived(
	[shownDocument, latestStep, clock, frozen],
	([$shown, $last, $clock, $frozen]): { standing: Standing; step: Step | null; held: boolean } => {
		const state = standing(
			$shown ? { id: $shown.document.id, source: $shown.source.kind } : null,
			$last,
			Math.max($clock, $last?.at ?? 0)
		);
		const own = $last && (state.kind === 'live' || state.kind === 'silent') ? $last.step : null;
		const held =
			$frozen !== null &&
			own !== null &&
			$frozen.document === own.document &&
			$frozen.epoch === own.epoch &&
			$frozen.time <= own.time;
		if ($frozen !== null && !held) frozen.set(null);
		return { standing: state, step: held ? $frozen : own, held };
	}
);

/** A step as a snapshot file: the state and controls the model was given, for analysis offline
 *  (`python -m fcs_apps.compositions.inspection <vessel> <strategy> --at <file>`). */
export function snapshot(step: Step): string {
	return JSON.stringify(
		{
			document: step.document,
			label: `t ${step.time.toFixed(2)} s, step ${step.step}`,
			epoch: step.epoch,
			step: step.step,
			time: step.time,
			x: step.x,
			u: step.u
		},
		null,
		1
	);
}
