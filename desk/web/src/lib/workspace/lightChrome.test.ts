import { describe, expect, it } from 'vitest';

// The workspace is already light; its text below 4.5:1 on white (grey-on-white labels) is darkened.
const sources = import.meta.glob(['./StatsPanel.svelte', '../components/MiniStat.svelte'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

describe('workspace contrast', () => {
    for (const [file, src] of Object.entries(sources)) {
        it(`${file}: no text lighter than slate-500 on white`, () => {
            expect(src.match(/(?<![\w-])text-slate-(?:100|200|300|400)(?![\w-])/g) ?? []).toEqual([]);
        });
    }
});
