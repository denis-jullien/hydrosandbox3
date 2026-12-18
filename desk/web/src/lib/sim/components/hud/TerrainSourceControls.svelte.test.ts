// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import TerrainSourceControls, { terrainStatusText } from './TerrainSourceControls.svelte';
import { terrainSource } from '$lib/sim/stores/terrainSource';
import { googleFailedKey, googleTilesStatus } from '$lib/sim/terrain/googleState';

afterEach(() => {
    terrainSource.setSource('open');
    terrainSource.setToken('');
    googleTilesStatus.set({ state: 'idle' });
    googleFailedKey.set(null);
    document.body.replaceChildren();
});

describe('terrain source controls', () => {
    it('the status line says what the Google layer does', () => {
        expect(terrainStatusText({ state: 'idle' }, '')).toBe('enter a Cesium ion token or a Google Maps key');
        expect(terrainStatusText({ state: 'loading' }, 'k')).toBe('loading Google 3D tiles…');
        expect(terrainStatusText({ state: 'streaming' }, 'k')).toBe('Google 3D tiles');
        expect(terrainStatusText({ state: 'unlevelled' }, 'k')).toBe("Google 3D tiles — sea level not found, placed unlevelled");
        expect(terrainStatusText({ state: 'error', message: '403 Forbidden' }, 'k')).toBe('Google 3D failed: 403 Forbidden — showing the open data');
    });

    it('choose Google 3D, enter the token (masked, show / hide), saved', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(TerrainSourceControls, { target });
        flushSync();
        expect(target.querySelector('input')).toBeNull();
        [...target.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Google 3D')!.click();
        flushSync();
        const input = target.querySelector('input')!;
        expect(input.type).toBe('password');
        expect(input.placeholder).toBe('Cesium ion token or Google Maps key');
        input.value = ' my-key ';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        flushSync();
        expect(get(terrainSource)).toEqual({ source: 'google', token: 'my-key' });
        target.querySelector<HTMLButtonElement>('button[aria-label="Show the token"]')!.click();
        flushSync();
        expect(target.querySelector('input')!.type).toBe('text');
        unmount(c);
    });

    it('choosing a source again retries a failed token (open data → Google 3D, or Google 3D clicked again)', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(TerrainSourceControls, { target });
        const chip = (label: string) => [...target.querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;
        terrainSource.setSource('google');
        terrainSource.setToken('k');
        googleFailedKey.set('k');                           // a blip at start-up latched it
        flushSync();
        chip('open data').click();
        chip('Google 3D').click();
        flushSync();
        expect(get(googleFailedKey)).toBeNull();
        googleFailedKey.set('k');
        chip('Google 3D').click();
        expect(get(googleFailedKey)).toBeNull();
        unmount(c);
    });
});
