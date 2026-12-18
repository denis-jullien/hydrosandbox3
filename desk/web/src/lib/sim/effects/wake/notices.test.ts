import { describe, expect, it } from 'vitest';
import { readFileSync } from 'fs';

describe('vendored FFT notices (MIT: the copyright notices ship with the code)', () => {
    const notices = readFileSync('static/THIRD_PARTY_NOTICES.txt', 'utf8');
    const fft = readFileSync('src/lib/sim/effects/wake/fft.ts', 'utf8');
    it("carries Poseidon's and gasgiant/FFT-Ocean's copyright lines", () => {
        for (const text of [notices, fft]) {
            expect(text).toContain('Copyright (c) 2026 owenyuwono');
            expect(text).toContain('Copyright (c) 2020 Ivan Pensionerov');
        }
    });
});
