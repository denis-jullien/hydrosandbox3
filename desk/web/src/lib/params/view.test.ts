// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import type { ParamRow } from './row';
import { collapsedGroups, groupRows, matchesFilter, splitMore } from './view';

const row = (name: string, extra: Partial<ParamRow> = {}): ParamRow => ({
    name, label: name.split('.').pop()!, unit: '', group: '', kind: 'float', value: 1, readOnly: false, description: '', ...extra,
});

describe('finding parameters', () => {
    it('the filter matches the label, the name, the description or the group, ignoring case', () => {
        const r = row('/fcs_waves.height', { description: 'significant wave height', group: 'sea' });
        for (const q of ['HEIGHT', 'fcs_waves', 'significant', 'sea', '  ']) expect(matchesFilter(r, q)).toBe(true);
        expect(matchesFilter(r, 'speed')).toBe(false);
    });

    it('free text and read-only rows go under "more"; a choice (a string with fixed values) stays', () => {
        const rows = [
            row('a'), row('b', { kind: 'string' }), row('c', { readOnly: true }), row('d', { kind: 'bool' }),
            row('e', { kind: 'string', options: ['x', 'y'] }), row('f', { kind: 'string', options: ['x'], readOnly: true }),
        ];
        const { main, more } = splitMore(rows);
        expect(main.map((r) => r.name)).toEqual(['a', 'd', 'e']);
        expect(more.map((r) => r.name)).toEqual(['b', 'c', 'f']);
    });

    it('groups: the ungrouped first, then by name, rows in their order', () => {
        const g = groupRows([row('x', { group: 'tuning.weight' }), row('y'), row('z', { group: 'observer' }), row('w', { group: 'tuning.weight' })]);
        expect(g.map((e) => [e.group, e.rows.map((r) => r.name)])).toEqual([['', ['y']], ['observer', ['z']], ['tuning.weight', ['x', 'w']]]);
    });

    it('groups in their source order when asked (a card per simulator group or CANopen object)', () => {
        const g = groupRows([row('x', { group: 'Waves' }), row('y', { group: 'Hull' }), row('z', { group: 'Waves' })], { sorted: false });
        expect(g.map((e) => [e.group, e.rows.map((r) => r.name)])).toEqual([['Waves', ['x', 'z']], ['Hull', ['y']]]);
    });

    it('a collapsed group is remembered', () => {
        collapsedGroups.toggle('node:fcs_waves/swell');
        expect(get(collapsedGroups).has('node:fcs_waves/swell')).toBe(true);
        expect(JSON.parse(localStorage.getItem('fcs-param-groups')!)).toContain('node:fcs_waves/swell');
        collapsedGroups.toggle('node:fcs_waves/swell');
        expect(get(collapsedGroups).has('node:fcs_waves/swell')).toBe(false);
    });
});
