<script lang="ts">
	// A wire along the route the layout gave it: straight runs with rounded corners, in the colour of
	// what it carries; dashed when it closes a loop.
	import { BaseEdge, type EdgeProps } from '@xyflow/svelte';
	import { marked, pointed } from './documentStore';
	import { flowColour, type RouteData } from './layout';

	let { id, data }: EdgeProps = $props();
	const route = $derived(data as RouteData);

	const RADIUS = 6;
	/** The polyline through `points` with its corners rounded. */
	function path(points: { x: number; y: number }[]): string {
		if (points.length < 2) return '';
		let d = `M ${points[0].x} ${points[0].y}`;
		for (let i = 1; i < points.length - 1; i++) {
			const [a, b, c] = [points[i - 1], points[i], points[i + 1]];
			const r = Math.min(
				RADIUS,
				Math.hypot(b.x - a.x, b.y - a.y) / 2,
				Math.hypot(c.x - b.x, c.y - b.y) / 2
			);
			const before = { x: b.x - Math.sign(b.x - a.x) * r, y: b.y - Math.sign(b.y - a.y) * r };
			const after = { x: b.x + Math.sign(c.x - b.x) * r, y: b.y + Math.sign(c.y - b.y) * r };
			d += ` L ${before.x} ${before.y} Q ${b.x} ${b.y} ${after.x} ${after.y}`;
		}
		const last = points[points.length - 1];
		return `${d} L ${last.x} ${last.y}`;
	}
</script>

<BaseEdge
	{id}
	path={path(route.points)}
	style="stroke: {flowColour(route.flow)}; stroke-width: {marked($pointed.signal, route)
		? 3.6
		: 1.6};{route.feedback ? ' stroke-dasharray: 5 4;' : ''}"
/>
