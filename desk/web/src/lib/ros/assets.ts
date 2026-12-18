// Pending foxglove_bridge asset fetches (the `assets` capability): one request id per fetch,
// settled by the server's fetchAssetResponse in any order. The bytes are copied because the
// response's DataView may share the socket's receive buffer.

import { FetchAssetStatus, type FetchAssetResponse } from '@foxglove/ws-protocol';

interface Pending {
    uri: string;
    resolve: (bytes: Uint8Array) => void;
    reject: (error: Error) => void;
}

export class AssetRequests {
    #next = 1;
    #pending = new Map<number, Pending>();

    open(uri: string): { id: number; promise: Promise<Uint8Array> } {
        const id = this.#next++;
        const promise = new Promise<Uint8Array>((resolve, reject) => {
            this.#pending.set(id, { uri, resolve, reject });
        });
        return { id, promise };
    }

    settle(response: FetchAssetResponse): void {
        const pending = this.#pending.get(response.requestId);
        if (!pending) return;
        this.#pending.delete(response.requestId);
        if (response.status === FetchAssetStatus.SUCCESS) {
            const { buffer, byteOffset, byteLength } = response.data;
            pending.resolve(new Uint8Array(buffer, byteOffset, byteLength).slice());
        } else {
            pending.reject(new Error(`${pending.uri}: ${response.error}`));
        }
    }

    rejectAll(reason: string): void {
        for (const pending of this.#pending.values()) pending.reject(new Error(`${pending.uri}: ${reason}`));
        this.#pending.clear();
    }

    get size(): number {
        return this.#pending.size;
    }
}
