// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('./tabs/ActuatorsTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));
vi.mock('./tabs/SensorsTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));
vi.mock('./tabs/PlantTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));
vi.mock('./DiagnosticsPane.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));

import DiagPane from './DiagPane.svelte';

describe('DiagPane', () => {
    it('one diagnostics view, no tab strip, drawn only while visible', () => {
        const props = $state({ kind: 'plant' as const, visible: false });
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(DiagPane, { target, props });
        flushSync();
        expect(target.querySelector('[data-testid="diag-tab"]')).toBeNull();
        expect(target.querySelectorAll('button[title^="View"]').length).toBe(0);
        props.visible = true;
        flushSync();
        expect(target.querySelector('[data-testid="diag-tab"]')).not.toBeNull();
        unmount(c);
        target.remove();
    });
});
