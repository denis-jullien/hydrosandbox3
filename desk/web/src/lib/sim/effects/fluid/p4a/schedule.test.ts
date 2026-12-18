import { describe, expect, it } from 'vitest';
import { finishKernels } from './sim';
import { tensionWGSL } from './wgsl';

describe('the spray solver’s finish pass per substep', () => {
    it('XSPH every substep; with surface tension, the normals and the tension on the last substep only', () => {
        expect(finishKernels(0, 3, true)).toEqual(['velFromPos', 'xsph', 'finalize']);
        expect(finishKernels(1, 3, true)).toEqual(['velFromPos', 'xsph', 'finalize']);
        expect(finishKernels(2, 3, true)).toEqual(['velFromPos', 'xsphNormals', 'tension', 'finalize']);
        expect(finishKernels(0, 1, true)).toEqual(['velFromPos', 'xsphNormals', 'tension', 'finalize']);
        expect(finishKernels(0, 2, false)).toEqual(['velFromPos', 'xsph', 'finalize']);
        expect(finishKernels(1, 2, false)).toEqual(['velFromPos', 'xsph', 'finalize']);
    });

    it("the tension's impulse spans the frame (P.e.w, the frame's dt), not one substep (P.a.x)", () => {
        expect(tensionWGSL).toContain('P.e.w * acc');
        expect(tensionWGSL).not.toContain('P.a.x * acc');
    });
});
