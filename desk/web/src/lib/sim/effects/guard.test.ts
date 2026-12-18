import { describe, expect, it, vi } from 'vitest';
import { guardLayer } from './guard';

describe('guardLayer', () => {
    it('runs the layer and drops it once on a throw', () => {
        const drop = vi.fn();
        const run = guardLayer('wake', () => { throw new Error('boom'); }, drop);
        run(); run();
        expect(drop).toHaveBeenCalledTimes(1);
        expect(drop).toHaveBeenCalledWith('wake', expect.any(Error));
    });
});
