// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@xyflow/svelte', () => import('./testing/xyflow'));
const watching = vi.hoisted(() => ({ count: 0 }));
vi.mock('$lib/ros/topics', () => ({
	watchTopics: () => (watching.count++, () => watching.count--)
}));

import ControllerPanel from './ControllerPanel.svelte';
import { openFailure, received, runningDocument, selection, shownDocument } from './documentStore';
import { frozen } from './live';
import { history, latestStep } from './stepStore';
import { step } from './testing/steps';

const text = (name: string) => readFileSync(`src/lib/inspect/fixtures/${name}.json`, 'utf8');

let destroy: (() => void) | null = null;
function render(visible = true) {
	const props = $state({ visible });
	const target = document.body.appendChild(document.createElement('div'));
	const component = mount(ControllerPanel, { target, props });
	flushSync();
	destroy = () => {
		unmount(component);
		target.remove();
	};
	return { target, props };
}
/** The pane once its diagram is placed (ELK answers later). */
async function drawn(visible = true) {
	const pane = render(visible);
	if (visible)
		await vi.waitFor(() => expect(pane.target.querySelector('[data-flow]')).not.toBeNull());
	return pane;
}
const blocks = (target: HTMLElement) =>
	[...target.querySelectorAll('[data-node]')].map((node) => node.getAttribute('data-node'));
/** A tick of the document on show arrives. */
function tick(over: object = {}) {
	const latest = step({ document: get(shownDocument)!.document.id, ...over });
	history.set([latest]);
	latestStep.set({ step: latest, at: Date.now() });
	flushSync();
}

beforeEach(() => {
	shownDocument.set(null);
	runningDocument.set(null);
	openFailure.set('');
	selection.set(null);
	latestStep.set(null);
	history.set([]);
	frozen.set(null);
});
afterEach(() => {
	destroy?.();
	destroy = null;
	vi.restoreAllMocks();
});

describe('ControllerPanel', () => {
	it('waits for a document, then draws its blocks, the craft as one; a click selects', async () => {
		const { target } = render();
		expect(target.textContent).toContain("Waiting for a running controller's document");
		received(text('sifly-mpc'));
		await vi.waitFor(() => expect(target.querySelector('[data-flow]')).not.toBeNull());
		expect(blocks(target)).toEqual([
			'setpoints',
			'measured state',
			'reference governor',
			'speed loop',
			'observer',
			'Regulating MPC',
			'sifly ROM'
		]);
		expect(target.querySelectorAll('path[data-edge]').length).toBeGreaterThan(10);
		target.querySelector<HTMLElement>('[data-node="observer"]')!.click();
		expect(get(selection)).toBe('observer');
	});

	it('opens the craft onto its parts and shuts it again', async () => {
		received(text('sifly-mpc'));
		const { target } = await drawn();
		target.querySelector<HTMLElement>('[data-node="sifly ROM"] button')!.click();
		await vi.waitFor(() => expect(blocks(target)).toContain('frame:sifly ROM'));
		expect(blocks(target)).toContain('Main');
		target.querySelector<HTMLElement>('[data-node="frame:sifly ROM"] button')!.click();
		await vi.waitFor(() => expect(blocks(target)).not.toContain('Main'));
	});

	it("watches the controller's document from the mount, its steps and their strip only while visible", async () => {
		received(text('sifly-mpc'));
		const { target, props } = await drawn(false);
		tick();
		expect(watching.count).toBe(1); // the document: it is sent once, and must not be missed
		expect(target.querySelector('canvas')).toBeNull(); // no strip to repaint
		expect(target.querySelector('[data-flow]')).toBeNull();
		props.visible = true;
		flushSync();
		expect(watching.count).toBe(2);
		expect(target.querySelector('canvas')).not.toBeNull();
		props.visible = false;
		flushSync();
		expect(watching.count).toBe(1);
		expect(target.querySelector('canvas')).toBeNull();
	});

	it("says the tick's time to the millisecond, and what it did", async () => {
		received(text('sifly-mpc'));
		const { target } = await drawn();
		tick({ time: 4812.35 });
		expect(target.textContent).toContain('t 4812.350 s');
		expect(target.textContent).toContain('live');
		tick({ time: 4812.4, accepted: false, source: 'last plan', status: 4 });
		expect(target.textContent).toContain('t 4812.400 s');
		expect(target.textContent).toContain('last plan (status 4)');
	});

	it('opens a file, and the same file again', async () => {
		const { target } = render();
		const picker = target.querySelector<HTMLInputElement>('input[type="file"]')!;
		const file = new File([text('document-craft')], 'toy.json', { type: 'application/json' });
		const pick = () => {
			Object.defineProperty(picker, 'files', { configurable: true, value: [file] });
			picker.dispatchEvent(new Event('change', { bubbles: true }));
		};
		const cleared = vi.spyOn(picker, 'value', 'set');
		pick();
		await vi.waitFor(() =>
			expect(get(shownDocument)?.source).toEqual({ kind: 'file', name: 'toy.json' })
		);
		// a browser tells no change for the file its input already holds: it is let go once read
		expect(cleared).toHaveBeenCalledWith('');
	});

	it('says why in place of the diagram when a block cannot be drawn, the header still there', async () => {
		vi.spyOn(console, 'error').mockImplementation(() => {});
		received(text('sifly-mpc'));
		const { target } = await drawn();
		// what no decoded step is: a block reads its port's value from nothing
		tick({ command: null });
		expect(target.querySelector('[role="alert"]')!.textContent).toMatch(
			/This could not be drawn: .+/
		);
		expect(target.querySelector('[data-flow]')).toBeNull();
		expect(target.textContent).toContain('Open…');
		tick();
		target.querySelector<HTMLElement>('[role="alert"] button')!.click();
		flushSync();
		expect(target.querySelector('[data-flow]')).not.toBeNull();
	});
});
