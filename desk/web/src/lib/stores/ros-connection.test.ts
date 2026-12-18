import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

// A fake FoxgloveClient per socket, whose events the test fires by hand.
const fake = vi.hoisted(() => {
    class FakeSocket {
        static OPEN = 1;
        readyState = 0;
        constructor(public url: string) {}
        close() { this.readyState = 3; }
    }
    class FakeClient {
        static SUPPORTED_SUBPROTOCOL = 'foxglove.websocket.v1';
        handlers = new Map<string, Array<(...args: unknown[]) => void>>();
        fetched: string[] = [];
        constructor(public options: { ws: FakeSocket }) { clients.push(this); }
        on(event: string, fn: (...args: unknown[]) => void) {
            this.handlers.set(event, [...(this.handlers.get(event) ?? []), fn]);
        }
        emit(event: string, ...args: unknown[]) { this.handlers.get(event)?.forEach((fn) => fn(...args)); }
        fetchAsset(uri: string) { this.fetched.push(uri); }
        subscribeConnectionGraph() {}
    }
    const clients: FakeClient[] = [];
    return { FakeSocket, FakeClient, clients };
});
vi.mock('@foxglove/ws-protocol', async (importOriginal) => ({
    ...(await importOriginal<typeof import('@foxglove/ws-protocol')>()),
    FoxgloveClient: fake.FakeClient,
}));

const { rosConnection } = await import('./ros-connection');

describe('rosConnection', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        vi.stubGlobal('WebSocket', fake.FakeSocket);
        vi.spyOn(console, 'log').mockImplementation(() => {});
        fake.clients.length = 0;
    });
    afterEach(() => {
        rosConnection.disconnect();
        vi.useRealTimers();
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
    });

    it("ignores a replaced connection's late close", async () => {
        rosConnection.connect('ws://h:8766');
        rosConnection.connect('ws://h:8865');
        const [a, b] = fake.clients;
        b.emit('serverInfo', { name: 'bridge', capabilities: ['assets'] });
        const asset = rosConnection.fetchAsset('file:///m.stl');
        let rejected: Error | null = null;
        asset.catch((e: Error) => { rejected = e; });

        a.emit('close');                                    // lands after B's serverInfo
        await vi.advanceTimersByTimeAsync(20_000);

        expect(get(rosConnection)).toEqual({ connected: true, url: 'ws://h:8865' });
        expect(rejected).toBeNull();
        expect(b.fetched).toEqual(['file:///m.stl']);
        expect(fake.clients).toHaveLength(2);              // no reconnect was scheduled

        b.emit('close');                                    // the live connection's own close still counts
        expect(get(rosConnection).connected).toBe(false);
        await vi.advanceTimersByTimeAsync(0);
        expect(rejected).not.toBeNull();
    });
});
