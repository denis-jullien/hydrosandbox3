<script lang="ts">
    import { graphConfig } from '$lib/stores/graph-config';
    import { Button } from '$lib/components/ui/button';
    import { Plus, Trash2, RotateCcw, X, Layers, ArrowUpDown } from '@lucide/svelte';
    import * as Select from '$lib/components/ui/select';
    import { getColor } from '$lib/utils/colors';
    import { expandSeries, guessUnits } from '$lib/stores/graphFields';
    import { STAT_CARDS, STAT_ROLES } from '$lib/types';
    import type { SeriesConfig, PlotConfig } from '$lib/types';
    import { drawers } from '$lib/stores/drawers';
    import { plotTitle } from '$lib/workspace/plotGroup';

    // Helper functions for scale/range configuration
    function getScaleRange(plot: PlotConfig, unit: string): 'auto' | [number, number] {
        return plot.scales?.[unit]?.range ?? 'auto';
    }

    function isAutoRange(range: 'auto' | [number, number]): boolean {
        return range === 'auto';
    }

    function getRangeMin(range: 'auto' | [number, number]): number {
        return Array.isArray(range) ? range[0] : 0;
    }

    function getRangeMax(range: 'auto' | [number, number]): number {
        return Array.isArray(range) ? range[1] : 100;
    }

    function toggleScaleRangeMode(plotId: number, unit: string, currentRange: 'auto' | [number, number]) {
        if (currentRange === 'auto') {
            graphConfig.setScaleRange(plotId, unit, [0, 100]);
        } else {
            graphConfig.setScaleRange(plotId, unit, 'auto');
        }
    }

    function updateScaleRangeMin(plotId: number, unit: string, currentRange: 'auto' | [number, number], newMin: number) {
        const max = Array.isArray(currentRange) ? currentRange[1] : 100;
        graphConfig.setScaleRange(plotId, unit, [newMin, max]);
    }

    function updateScaleRangeMax(plotId: number, unit: string, currentRange: 'auto' | [number, number], newMax: number) {
        const min = Array.isArray(currentRange) ? currentRange[0] : 0;
        graphConfig.setScaleRange(plotId, unit, [min, newMax]);
    }

    // Get unique units for a plot
    function getPlotUnits(plot: PlotConfig): string[] {
        return [...new Set(plot.series.map(s => s.units))];
    }

    // Opened from the toolbar, or at a plot from its panel's ⚙ (scrolled to it).
    $effect(() => {
        const id = $drawers.open === 'graphs' ? $drawers.plotId : null;
        if (id === null) return;
        requestAnimationFrame(() => document.getElementById(`plot-editor-${id}`)?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
    });

    const availableFields = $derived($graphConfig.availableFields);
    // Readable names (the raw field as the tooltip).
    const labelOf = (field: string): string => $graphConfig.fieldLabels[field] ?? field;
    const plots = $derived($graphConfig.plots);

    const stats = $derived($graphConfig.stats);

    // Fields that are already assigned to any plot (patterns expanded)
    const assignedFields = $derived(
        new Set(plots.flatMap((p: PlotConfig) => expandSeries(p.series, availableFields).map((s) => s.key)))
    );

    // Fields available for adding (not yet assigned)
    const unassignedFields = $derived(
        availableFields.filter((f: string) => !assignedFields.has(f))
    );

    function addSeriesToPlot(plotId: number, fieldKey: string) {
        const newSeries: SeriesConfig = {
            key: fieldKey,
            label: labelOf(fieldKey),
            units: guessUnits(fieldKey)
        };
        graphConfig.addSeries(plotId, newSeries);
    }

    function handleReset() {
        graphConfig.reset();
    }
</script>

<!-- GraphConfigEditor — the graph setup (the cards' fields, each plot's title and series), the content of
     the workspace's Configure Graphs drawer. -->
<div class="space-y-6 p-4">
    <p class="text-sm text-slate-600">
        Choose each card's field and the data series on each plot: a field is a topic and the path in its message, and a '*' in a series stands for every field it matches. Use the fill option to shade the area between two series. Changes are saved automatically.
    </p>

    <div class="space-y-6">
        <!-- Available Fields Info -->
        {#if availableFields.length === 0}
            <div class="text-sm text-slate-500 bg-slate-50 p-3 rounded border border-slate-200">
                No data fields available yet. Connect to ROS to see available fields.
            </div>
        {:else}
            <div class="text-xs text-slate-500">
                {availableFields.length} fields available, {unassignedFields.length} unassigned
            </div>
        {/if}

        <!-- Stat cards: each card's field (the attitude visualizer shows Pitch and Roll, the ranger Height) -->
        <div class="border border-slate-200 rounded-lg bg-white">
            <div class="px-3 py-2 border-b border-slate-100 bg-slate-50 rounded-t-lg">
                <span class="text-sm font-medium text-slate-700">Cards</span>
            </div>
            <div class="p-3 space-y-1.5">
                {#each STAT_ROLES as role (role)}
                    <div class="flex items-center gap-2 text-xs">
                        <span class="w-20 flex-shrink-0 text-slate-600 font-medium">{STAT_CARDS[role].label}</span>
                        <Select.Root type="single" value={stats[role]} onValueChange={(v) => graphConfig.setStat(role, v)}>
                            <Select.Trigger class="h-7 text-xs flex-1 min-w-0">
                                <span class="truncate" title={stats[role]}>{stats[role] ? labelOf(stats[role]) : 'None'}</span>
                            </Select.Trigger>
                            <Select.Content>
                                <Select.Item value="" label="None">None</Select.Item>
                                {#if stats[role] && !availableFields.includes(stats[role])}
                                    <Select.Item value={stats[role]} label={labelOf(stats[role])} title={stats[role]}>{labelOf(stats[role])}</Select.Item>
                                {/if}
                                {#each availableFields as field (field)}
                                    <Select.Item value={field} label={labelOf(field)} title={field}>{labelOf(field)}</Select.Item>
                                {/each}
                            </Select.Content>
                        </Select.Root>
                    </div>
                {/each}
            </div>
        </div>

        <!-- Plots -->
        {#each plots as plot, plotIndex (plot.id)}
            <div id="plot-editor-{plot.id}" class="border border-slate-200 rounded-lg bg-white">
                <div class="flex items-center justify-between gap-2 px-3 py-2 border-b border-slate-100 bg-slate-50 rounded-t-lg">
                    <input class="h-7 min-w-0 flex-1 rounded border border-slate-200 bg-white px-2 text-sm font-medium text-slate-900 placeholder:text-slate-500"
                        aria-label="Plot {plotIndex + 1} title" value={plot.title ?? ''} placeholder={plotTitle({ ...plot, title: '' }, plotIndex)}
                        onchange={(e) => graphConfig.setTitle(plot.id, e.currentTarget.value)} />
                    <Button
                        variant="ghost"
                        size="sm"
                        class="h-6 w-6 p-0 text-slate-400 hover:text-red-500"
                        onclick={() => graphConfig.removePlot(plot.id)}
                        disabled={plots.length <= 1}
                    >
                        <Trash2 class="w-3 h-3" />
                    </Button>
                </div>

                <div class="p-3 space-y-3">
                    <!-- Series list -->
                    {#each plot.series as series, seriesIndex (series.key)}
                        <div class="flex items-center gap-2 p-2 bg-slate-50 rounded border border-slate-100">
                            <div
                                class="w-3 h-3 rounded-full flex-shrink-0"
                                style="background-color: {getColor(seriesIndex)}"
                            ></div>
                            <div class="flex-1 min-w-0 space-y-1">
                                <input
                                    type="text"
                                    value={series.label}
                                    onchange={(e) => graphConfig.updateSeries(plot.id, series.key, { label: e.currentTarget.value })}
                                    class="w-full text-sm font-medium text-slate-700 bg-transparent border-b border-transparent hover:border-slate-300 focus:border-blue-500 focus:outline-none px-0"
                                />
                                <div class="flex items-center gap-2 text-xs text-slate-400">
                                    <span class="truncate">{series.key}</span>
                                    <input
                                        type="text"
                                        value={series.units}
                                        onchange={(e) => graphConfig.updateSeries(plot.id, series.key, { units: e.currentTarget.value })}
                                        placeholder="units"
                                        class="w-12 bg-transparent border-b border-transparent hover:border-slate-300 focus:border-blue-500 focus:outline-none"
                                    />
                                </div>
                                <!-- Band with dropdown -->
                                {#if plot.series.length > 1}
                                    <div class="flex items-center gap-1 text-xs">
                                        <Layers class="w-3 h-3 text-slate-400" />
                                        <Select.Root
                                            type="single"
                                            value={series.bandWith || ''}
                                            onValueChange={(v) => {
                                                graphConfig.setBand(plot.id, series.key, v || undefined);
                                            }}
                                        >
                                            <Select.Trigger class="h-5 text-xs px-1 py-0 min-w-[80px] {series.bandWith ? 'bg-blue-50 border-blue-200' : ''}">
                                                {series.bandWith ? plot.series.find(s => s.key === series.bandWith)?.label || series.bandWith : 'No fill'}
                                            </Select.Trigger>
                                            <Select.Content>
                                                <Select.Item value="" label="No fill">No fill</Select.Item>
                                                {#each plot.series.filter(s => s.key !== series.key) as otherSeries (otherSeries.key)}
                                                    <Select.Item value={otherSeries.key} label={otherSeries.label}>
                                                        {otherSeries.label}
                                                    </Select.Item>
                                                {/each}
                                            </Select.Content>
                                        </Select.Root>
                                    </div>
                                {/if}
                            </div>
                            <Button
                                variant="ghost"
                                size="sm"
                                class="h-6 w-6 p-0 text-slate-400 hover:text-red-500 flex-shrink-0"
                                onclick={() => graphConfig.removeSeries(plot.id, series.key)}
                            >
                                <X class="w-3 h-3" />
                            </Button>
                        </div>
                    {/each}

                    <!-- Add series dropdown -->
                    {#if unassignedFields.length > 0}
                        <Select.Root
                            type="single"
                            onValueChange={(v) => {
                                if (v) {
                                    addSeriesToPlot(plot.id, v);
                                }
                            }}
                        >
                            <Select.Trigger class="w-full h-8 text-xs">
                                <Plus class="w-3 h-3 mr-1" />
                                Add series...
                            </Select.Trigger>
                            <Select.Content>
                                {#each unassignedFields as field (field)}
                                    <Select.Item value={field} label={labelOf(field)} title={field}>{labelOf(field)}</Select.Item>
                                {/each}
                            </Select.Content>
                        </Select.Root>
                    {:else if plot.series.length === 0}
                        <div class="text-xs text-slate-400 text-center py-2">
                            All fields are assigned to other plots
                        </div>
                    {/if}

                    <!-- Y-Axis Configuration (per unit) -->
                    {#if plot.series.length > 0}
                        <div class="pt-2 border-t border-slate-100">
                            <div class="text-[10px] font-medium text-slate-500 uppercase tracking-wide mb-2">Y-Axis Scales</div>
                            <div class="space-y-1.5">
                                {#each getPlotUnits(plot) as unit (unit)}
                                    {@const range = getScaleRange(plot, unit)}
                                    <div class="flex items-center gap-2 text-xs">
                                        <ArrowUpDown class="w-3 h-3 text-slate-400" />
                                        <span class="w-12 text-slate-600 font-medium">{unit}</span>
                                        <button
                                            type="button"
                                            onclick={() => toggleScaleRangeMode(plot.id, unit, range)}
                                            class="px-1.5 py-0.5 rounded text-[10px] font-medium {isAutoRange(range) ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'}"
                                        >
                                            {isAutoRange(range) ? 'Auto' : 'Fixed'}
                                        </button>
                                        {#if !isAutoRange(range)}
                                            <input
                                                type="number"
                                                value={getRangeMin(range)}
                                                onchange={(e) => updateScaleRangeMin(plot.id, unit, range, parseFloat(e.currentTarget.value))}
                                                class="w-14 px-1 py-0.5 text-[10px] border border-slate-200 rounded bg-white"
                                                placeholder="min"
                                            />
                                            <span class="text-slate-400">→</span>
                                            <input
                                                type="number"
                                                value={getRangeMax(range)}
                                                onchange={(e) => updateScaleRangeMax(plot.id, unit, range, parseFloat(e.currentTarget.value))}
                                                class="w-14 px-1 py-0.5 text-[10px] border border-slate-200 rounded bg-white"
                                                placeholder="max"
                                            />
                                        {/if}
                                    </div>
                                {/each}
                            </div>
                        </div>
                    {/if}
                </div>
            </div>
        {/each}

        <!-- Add Plot Button -->
        <Button
            variant="outline"
            class="w-full h-9 text-sm"
            onclick={() => graphConfig.addPlot()}
        >
            <Plus class="w-4 h-4 mr-2" />
            Add Plot
        </Button>
    </div>

    <div class="flex justify-between gap-2 border-t border-slate-200 pt-4">
        <Button variant="outline" onclick={handleReset} class="gap-2">
            <RotateCcw class="w-4 h-4" />
            Reset to Defaults
        </Button>
        <Button onclick={drawers.close}>Done</Button>
    </div>
</div>
