// The controller document on show, and which of its blocks is selected: shared by the Controller
// pane (the diagram) and the Inspector pane. A document comes from the running controller (its
// latched topic) or from a file the user opens or drops; a file stays on show until the user asks
// for the running controller again.

import { get, writable } from 'svelte/store';
import { NotADocument, parse, parseText } from './parse';
import type { Document, Port } from './types';

/** Where the document on show came from. */
export type Source = { kind: 'file'; name: string } | { kind: 'topic' };

export const shownDocument = writable<{ document: Document; source: Source } | null>(null);
/** The running controller's document, whatever is on show. */
export const runningDocument = writable<Document | null>(null);
/** Why the last thing opened is not shown. */
export const openFailure = writable('');
/** The selected block's name. */
export const selection = writable<string | null>(null);
/** What a port or a wire carries, and as what: a command and the reference it is pulled to have one
 *  name and are two signals. */
export type Signal = Pick<Port, 'flow' | 'carries'>;
/** What the pointer is on: a signal, every wire and port of which is marked, and a block named
 *  elsewhere (a row of the Forces table), marked in the diagram. */
export const pointed = writable<{ signal: Signal | null; block: string | null }>({
	signal: null,
	block: null
});
/** Whether `on` (a port, a wire) is of the signal pointed at. */
export const marked = (signal: Signal | null, on: Signal): boolean =>
	signal !== null && signal.flow === on.flow && signal.carries === on.carries;

const RUNNING = "the running controller's document";

function show(document: Document, source: Source): void {
	if (get(shownDocument)?.document.id !== document.id) selection.set(null);
	shownDocument.set({ document, source });
	openFailure.set('');
}

/** Shows the document in `text` (a file's content), or says why not; what was shown stays. */
export function openText(text: string, name: string): void {
	try {
		show(parseText(text), { kind: 'file', name });
	} catch (error) {
		if (!(error instanceof NotADocument)) throw error;
		openFailure.set(`${name}: ${error.message}`);
	}
}

export async function openFile(file: File): Promise<void> {
	openText(await file.text(), file.name);
}

/**
 * The running controller's document arrived (a decoded std_msgs/String). It is shown unless a file
 * is on show; one this viewer cannot read is said, and what was shown stays.
 */
export function received(text: string): void {
	try {
		const document = parse(JSON.parse(text));
		runningDocument.set(document);
		if (get(shownDocument)?.source.kind !== 'file') show(document, { kind: 'topic' });
		else if (get(openFailure).startsWith(RUNNING)) openFailure.set(''); // it is readable again
	} catch (error) {
		if (!(error instanceof NotADocument) && !(error instanceof SyntaxError)) throw error;
		runningDocument.set(null);
		openFailure.set(`${RUNNING}: ${error.message}`);
	}
}

/** Back to the running controller's document, from a file. */
export function showRunning(): void {
	const document = get(runningDocument);
	if (document) show(document, { kind: 'topic' });
}
