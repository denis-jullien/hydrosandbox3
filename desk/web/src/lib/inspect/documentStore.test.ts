import { readFileSync } from 'node:fs';
import { get } from 'svelte/store';
import { beforeEach, describe, expect, it } from 'vitest';
import {
	marked,
	openFailure,
	openText,
	received,
	runningDocument,
	selection,
	showRunning,
	shownDocument
} from './documentStore';

import { layout, type RouteData } from './layout';
import { parseText } from './parse';

const craft = readFileSync('src/lib/inspect/fixtures/document-craft.json', 'utf8');

describe('pointing at a signal', () => {
	it('marks the wires of that name and flow: a command, not the reference of its name', async () => {
		const { diagram } = parseText(readFileSync('src/lib/inspect/fixtures/sifly-mpc.json', 'utf8'));
		const { edges } = await layout(diagram, new Set());
		const mpc = diagram.blocks.find((b) => b.role === 'mpc')!;
		const ends = (port: { flow: string; carries: string }) =>
			edges
				.filter((e) => marked(port as never, e.data as RouteData))
				.map((e) => `${e.source} > ${e.target}`)
				.sort();
		// the MPC is handed the governor's reference for a command, and answers with the command
		expect(ends(mpc.outputs.find((p) => p.name === 'elevator_P_cmd')!)).toEqual([
			'Regulating MPC > elevator_P',
			'Regulating MPC > observer'
		]);
		expect(ends(mpc.inputs.find((p) => p.name === 'elevator_P_cmd')!)).toEqual([
			'reference governor > Regulating MPC'
		]);
		expect(marked(null, mpc.inputs[0])).toBe(false);
	});
});

describe('the document on show', () => {
	beforeEach(() => {
		shownDocument.set(null);
		runningDocument.set(null);
		openFailure.set('');
		selection.set(null);
	});

	it('is the file opened, nothing selected', () => {
		selection.set('shaft');
		openText(craft, 'toy.json');
		expect(get(shownDocument)?.document.name).toBe('toy');
		expect(get(shownDocument)?.source).toEqual({ kind: 'file', name: 'toy.json' });
		expect(get(selection)).toBeNull();
		expect(get(openFailure)).toBe('');
	});

	it('stays when what is opened next is not a document, and the reason is said', () => {
		openText(craft, 'toy.json');
		openText(JSON.stringify({ ...JSON.parse(craft), version: 5 }), 'newer.json');
		expect(get(shownDocument)?.source).toEqual({ kind: 'file', name: 'toy.json' });
		expect(get(openFailure)).toBe(
			'newer.json: this viewer reads version 9 documents, got version 5'
		);
		openText('not json', 'notes.txt');
		expect(get(openFailure)).toMatch(/^notes.txt: not JSON/);
	});

	it("is the running controller's as soon as it arrives", () => {
		received(craft);
		expect(get(shownDocument)?.source).toEqual({ kind: 'topic' });
		expect(get(runningDocument)?.name).toBe('toy');
	});

	it('stays a file the user opened when the controller arrives, until asked for the running one', () => {
		const regulating = readFileSync('src/lib/inspect/fixtures/document-regulating.json', 'utf8');
		openText(craft, 'toy.json');
		received(regulating);
		expect(get(shownDocument)?.source.kind).toBe('file');
		expect(get(runningDocument)?.kind).toBe('regulating');
		showRunning();
		expect(get(shownDocument)).toMatchObject({
			source: { kind: 'topic' },
			document: { kind: 'regulating' }
		});
	});

	it('keeps the selection when the same document arrives again, drops it for another', () => {
		const regulating = readFileSync('src/lib/inspect/fixtures/document-regulating.json', 'utf8');
		received(craft);
		selection.set('shaft');
		received(craft); // a controller restarted with the same controller
		expect(get(selection)).toBe('shaft');
		received(regulating);
		expect(get(selection)).toBeNull();
	});

	it("says so when the running controller's document is one it cannot read", () => {
		received(JSON.stringify({ ...JSON.parse(craft), version: 5 }));
		expect(get(shownDocument)).toBeNull();
		expect(get(openFailure)).toContain(
			"the running controller's document: this viewer reads version 9"
		);
		received('{');
		expect(get(openFailure)).toContain("the running controller's document");
	});

	it('stops saying so, with a file on show, once the running document can be read again', () => {
		openText(craft, 'toy.json');
		received('{');
		expect(get(openFailure)).toContain("the running controller's document");
		received(craft);
		expect(get(openFailure)).toBe('');
		expect(get(shownDocument)?.source).toEqual({ kind: 'file', name: 'toy.json' }); // still the file
		// a file that could not be opened is another matter: the running document does not clear it
		openText('{}', 'broken.json');
		received(craft);
		expect(get(openFailure)).toContain('broken.json');
	});
});
