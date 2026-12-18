import { describe, expect, it } from 'vitest';

// The graphics settings (a drawer) and the diagnostics (workspace panels) sit on white: light, without a
// card of their own (the drawer or the pane is their frame).
const sources = import.meta.glob(['./GraphicsPanel.svelte', './DiagPane.svelte', './tabs/*.svelte'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const DARK = /(?<![\w-])(?:bg-slate-[6-9]00(?:\/\d+)?|(?:hover:)?text-slate-(?:50|100|200|300)|border-slate-[6-8]00(?:\/\d+)?|text-(?:amber|rose|red|emerald|sky)-(?:50|100|200|300|400)|bg-(?:sky|emerald|red|amber|rose)-500\/\d+|hover:bg-slate-800(?:\/\d+)?)(?![\w-])/g;
const LIGHT = ['./GraphicsPanel.svelte', './DiagPane.svelte', './tabs/ActuatorsTab.svelte', './tabs/PlantTab.svelte', './tabs/SensorsTab.svelte'];

describe('light panels', () => {
    for (const file of LIGHT) {
        it(`${file}: no dark classes, no card`, () => {
            expect(sources[file], file).toBeDefined();
            expect(sources[file].match(DARK) ?? []).toEqual([]);
            expect(sources[file]).not.toMatch(/<Card\b/);
        });
    }
});
