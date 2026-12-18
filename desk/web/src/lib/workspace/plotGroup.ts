// A plot of the graph setup as its panel shows it: its title and its chart configuration (moved from
// the dashboard page).
import { expandSeries } from '$lib/stores/graphFields';
import { getColor } from '$lib/utils/colors';
import type { PlotConfig } from '$lib/types';

/** Its title; else its series' labels, each once, joined ("Height · Range · Speed"); else "Plot n". */
export function plotTitle(plot: PlotConfig, index: number): string {
    const title = plot.title?.trim();
    if (title) return title;
    const labels = [...new Set(plot.series.map((s) => s.label.trim()).filter(Boolean))];
    return labels.length ? labels.join(' · ') : `Plot ${index + 1}`;
}

export interface PlotGroup {
    id: number;
    series: { key: string; label: string; unit: string; color: string; scale: string }[];
    bands: { series: [number, number]; fill: string }[];
    scales: Record<string, { auto: boolean; range?: [number, number] }>;
    axes: { scale: string; label: string }[];
}

/** A plot's chart: its series ('*' patterns expanded), a y scale and axis per unit (auto unless a
 *  range is set), a band between a series and its `bandWith`. */
export function plotGroup(plot: PlotConfig, availableFields: string[]): PlotGroup {
    const expanded = expandSeries(plot.series, availableFields);
    const units = [...new Set(expanded.map((s) => s.units))];
    const series = expanded.map((s, i) => ({ key: s.key, label: s.label, unit: s.units, color: getColor(i), scale: s.units }));
    const bands: PlotGroup['bands'] = [];
    expanded.forEach((s, i) => {
        if (!s.bandWith) return;
        const j = expanded.findIndex((t) => t.key === s.bandWith);
        // uPlot series indices are 1-based (0 is time)
        if (j !== -1) bands.push({ series: [i + 1, j + 1], fill: series[i].color + '1A' });
    });
    const scales: PlotGroup['scales'] = {};
    for (const unit of units) {
        const range = plot.scales?.[unit]?.range;
        scales[unit] = Array.isArray(range) ? { auto: false, range } : { auto: true };
    }
    return { id: plot.id, series, bands, scales, axes: units.map((unit) => ({ scale: unit, label: unit })) };
}

/** A chart's data: the time column, then each key's column (nulls when missing). */
export function chartData(keys: string[], dataMap: Map<string, (number | null)[]>): [number[], ...(number | null)[][]] {
    const t = (dataMap.get('time') ?? []) as number[];
    return [t, ...keys.map((k) => dataMap.get(k) ?? new Array<number | null>(t.length).fill(null))];
}
