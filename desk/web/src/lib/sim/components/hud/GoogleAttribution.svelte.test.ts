// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import GoogleAttribution from './GoogleAttribution.svelte';
import { googleAttributions, googleTilesStatus } from '$lib/sim/terrain/googleState';
import { terrainSource } from '$lib/sim/stores/terrainSource';

afterEach(() => {
    googleTilesStatus.set({ state: 'idle' });
    googleAttributions.set('');
    terrainSource.setToken('');
    document.body.replaceChildren();
});

describe('GoogleAttribution', () => {
    it("shows the Google Maps logo and the credits while their tiles are shown, nothing otherwise", () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(GoogleAttribution, { target });
        flushSync();
        expect(target.querySelector('img')).toBeNull();
        googleTilesStatus.set({ state: 'streaming' });
        googleAttributions.set('Data SIO, NOAA; Imagery ©2026 Airbus');
        flushSync();
        const logo = target.querySelector('img')!;
        expect(logo.getAttribute('alt')).toBe('Google Maps');
        expect(logo.getAttribute('src')).toBe('/attribution/google-maps-logo-white.svg');
        expect(target.querySelector('img[alt="Cesium ion"]')).toBeNull();   // a Google key: no ion
        expect(target.textContent).toContain('Imagery ©2026 Airbus');
        googleTilesStatus.set({ state: 'error', message: 'x' });
        flushSync();
        expect(target.querySelector('img')).toBeNull();
        unmount(c);
    });

    it('through a Cesium ion token, the Cesium ion logo beside Google Maps', () => {
        terrainSource.setToken('eyJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJ0ZXN0In0.sig');
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(GoogleAttribution, { target });
        googleTilesStatus.set({ state: 'streaming' });
        flushSync();
        expect(target.querySelector('img[alt="Google Maps"]')).not.toBeNull();
        expect(target.querySelector('img[alt="Cesium ion"]')?.getAttribute('src')).toBe('/attribution/cesium-ion-credit.png');
        unmount(c);
    });
});
