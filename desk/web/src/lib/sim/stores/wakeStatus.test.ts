import { describe, expect, it } from 'vitest';
import { strutGridStatus } from './wakeStatus';

describe('strutGridStatus (the Graphics panel: what the strut band runs)', () => {
    it('the running grid, whatever the choice', () => {
        expect(strutGridStatus('auto', { n: 1024, dx: 0.02 })).toBe('running 1024² at 2 cm');
        expect(strutGridStatus(2048, { n: 2048, dx: 0.02 })).toBe('running 2048² at 2 cm');
    });
    it('says when the chosen grid was overridden (the workgroup FFT failed its check: the fallback runs)', () => {
        expect(strutGridStatus(2048, { n: 512, dx: 0.04 })).toBe('running 512² at 4 cm (2048² did not pass the GPU check)');
    });
    it('says when the spectral wake is off, and nothing while it builds or on Low', () => {
        expect(strutGridStatus('auto', 'off')).toBe('spectral wake off: its GPU check failed (see the console; reload to retry)');
        expect(strutGridStatus(1024, null)).toBeNull();
    });
});
