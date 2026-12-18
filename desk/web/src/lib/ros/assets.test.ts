import { describe, expect, it } from 'vitest';
import { FetchAssetStatus, type FetchAssetResponse } from '@foxglove/ws-protocol';
import { AssetRequests } from './assets';

const ok = (requestId: number, bytes: number[]) => ({
    op: 4, requestId, status: FetchAssetStatus.SUCCESS, data: new DataView(new Uint8Array(bytes).buffer),
}) as unknown as FetchAssetResponse;
const failed = (requestId: number, error: string) => ({
    op: 4, requestId, status: FetchAssetStatus.ERROR, error,
}) as unknown as FetchAssetResponse;

describe('AssetRequests', () => {
    it('resolves each request by its id, in any order, with a copy of the bytes', async () => {
        const requests = new AssetRequests();
        const a = requests.open('file:///a.stl');
        const b = requests.open('file:///b.panels');
        expect(a.id).not.toBe(b.id);
        const payload = ok(b.id, [1, 2]);
        requests.settle(payload);
        requests.settle(ok(a.id, [9]));
        expect(Array.from(await a.promise)).toEqual([9]);
        const bytes = await b.promise;
        expect(Array.from(bytes)).toEqual([1, 2]);
        new Uint8Array((payload as unknown as { data: DataView }).data.buffer).fill(0);
        expect(Array.from(bytes)).toEqual([1, 2]);
        expect(requests.size).toBe(0);
    });
    it('rejects an error status with the uri and the server message', async () => {
        const requests = new AssetRequests();
        const r = requests.open('file:///x.panels');
        requests.settle(failed(r.id, 'not allowed'));
        await expect(r.promise).rejects.toThrow('file:///x.panels: not allowed');
    });
    it('ignores unknown ids and rejects everything pending on rejectAll', async () => {
        const requests = new AssetRequests();
        const r = requests.open('file:///y.stl');
        requests.settle(ok(r.id + 100, [1]));
        requests.rejectAll('disconnected');
        await expect(r.promise).rejects.toThrow('file:///y.stl: disconnected');
        expect(requests.size).toBe(0);
    });
});
