import { describe, expect, it } from 'vitest';
import { chartData, plotGroup, plotTitle } from './plotGroup';

describe('plot title', () => {
    const series = [
        { key: 'h', label: 'Height', units: 'm' },
        { key: 'fcs_sample_rangefinder_distances_m_*', label: 'Range', units: 'm' },
        { key: 'v', label: 'Speed', units: 'm/s' },
    ];
    it("its title, else its series' labels joined", () => {
        expect(plotTitle({ id: 0, series, title: '  Flight  ' }, 0)).toBe('Flight');
        expect(plotTitle({ id: 0, series }, 0)).toBe('Height · Range · Speed');
        expect(plotTitle({ id: 0, series, title: '' }, 0)).toBe('Height · Range · Speed');
    });
    it('each label once; an empty plot by its place', () => {
        expect(plotTitle({ id: 0, series: [series[0], { key: 'h2', label: 'Height', units: 'm' }] }, 0)).toBe('Height');
        expect(plotTitle({ id: 3, series: [] }, 2)).toBe('Plot 3');
    });
});

describe('plot chart configuration', () => {
    it('a y scale per unit (auto unless a range is set), an axis per unit, bands between series', () => {
        const g = plotGroup({
            id: 2,
            series: [
                { key: 'pos', label: 'Position', units: 'rad', bandWith: 'cmd' },
                { key: 'cmd', label: 'Command', units: 'rad' },
                { key: 'v', label: 'Speed', units: 'm/s' },
            ],
            scales: { 'm/s': { range: [0, 15] } },
        }, []);
        expect(g.scales).toEqual({ rad: { auto: true }, 'm/s': { auto: false, range: [0, 15] } });
        expect(g.axes).toEqual([{ scale: 'rad', label: 'rad' }, { scale: 'm/s', label: 'm/s' }]);
        expect(g.bands.map((b) => b.series)).toEqual([[1, 2]]);
        expect(g.series.map((s) => s.scale)).toEqual(['rad', 'rad', 'm/s']);
    });

    it('chart data: time first, a missing field as nulls', () => {
        const data = new Map<string, (number | null)[]>([['time', [0, 1]], ['a', [5, 6]]]);
        expect(chartData(['a', 'b'], data)).toEqual([[0, 1], [5, 6], [null, null]]);
    });
});
