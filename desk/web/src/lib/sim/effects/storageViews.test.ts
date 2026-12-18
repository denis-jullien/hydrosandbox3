import { describe, expect, it } from 'vitest';
import { instancedArray } from 'three/tsl';
import { plainU32View } from './storageViews';

describe('a plain view of an atomic u32 buffer', () => {
    it('is the same GPU buffer, read and written without atomics', () => {
        const atomic: any = instancedArray(1024, 'uint').toAtomic();
        const plain: any = plainU32View(atomic);
        expect(atomic.isAtomic).toBe(true);
        expect(plain.isAtomic).toBe(false);
        expect(plain.value).toBe(atomic.value);
        expect(plain.bufferCount).toBe(1024);
    });
});
