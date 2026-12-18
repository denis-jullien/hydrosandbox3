// A live value of the controller sent to a plot: the dashboard plots any field of any topic, and a
// step's fields are telemetry like the rest.

import { get } from 'svelte/store';
import { graphConfig } from '$lib/stores/graph-config';

/** The plot the Inspector's values go to: made when asked for and not there. */
export const PLOT = 'Controller';

/** What a row's live value is to the plots: its field, and how its series is labelled. */
export interface Plotted {
	field: string;
	label: string;
	/** The field's own unit, SI: a plot draws what the message carries. */
	unit: string;
}

/** Adds `plotted` to the plot titled `PLOT`, once; the plot is made first when there is none. */
export function plot({ field, label, unit }: Plotted): void {
	let to = get(graphConfig).plots.find((found) => found.title === PLOT);
	if (!to) {
		graphConfig.addPlot();
		to = get(graphConfig).plots.at(-1)!;
		graphConfig.setTitle(to.id, PLOT);
	}
	if (!to.series.some((series) => series.key === field))
		graphConfig.addSeries(to.id, { key: field, label, units: unit });
}
