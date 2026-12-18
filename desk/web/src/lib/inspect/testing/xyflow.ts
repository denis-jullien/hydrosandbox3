// @xyflow/svelte for the component tests (`vi.mock('@xyflow/svelte', () => import('./testing/xyflow'))`):
// the diagram's own components are drawn for real, Svelte Flow's canvas is not.
export { default as SvelteFlow } from './FlowStub.svelte';
export { default as Handle } from './HandleStub.svelte';
export { default as BaseEdge } from './EdgeStub.svelte';
export { default as Background } from './Nothing.svelte';
export { default as Controls } from './Nothing.svelte';
export const Position = { Left: 'left', Right: 'right', Top: 'top', Bottom: 'bottom' };
export const useSvelteFlow = () => ({ fitView: () => {} });
