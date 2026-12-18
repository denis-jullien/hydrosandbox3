// What the spectral wake's strut band actually runs, next to the grid chosen in the Graphics panel: a
// choice the device cannot run (the workgroup FFT failing its check falls back to the radix-2 FFT's
// sizes), or a wake that is off, shows there instead of a lit chip that says otherwise.
import { writable } from 'svelte/store';
import type { StrutGrid } from './viewerOptions';

/** The running strut band; 'off': the wake's GPU check failed (the layer is off); null: none (Low, or building). */
export type ActiveStrut = { n: number; dx: number } | 'off' | null;
export const activeStrut = writable<ActiveStrut>(null);

/** The panel's line under the strut-grid chips (null: nothing to say). */
export function strutGridStatus(choice: StrutGrid, active: ActiveStrut): string | null {
    if (active === null) return null;
    if (active === 'off') return 'spectral wake off: its GPU check failed (see the console; reload to retry)';
    const running = `running ${active.n}² at ${Math.round(active.dx * 100)} cm`;
    return choice !== 'auto' && choice !== active.n ? `${running} (${choice}² did not pass the GPU check)` : running;
}
