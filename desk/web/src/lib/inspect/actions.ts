// What a diagram's nodes can ask of the pane that shows them (Svelte context).

export const ACTIONS = Symbol('diagram actions');

export interface Actions {
	/** Open a block onto the blocks inside it, or shut it into one block. */
	toggle(holder: string): void;
}
