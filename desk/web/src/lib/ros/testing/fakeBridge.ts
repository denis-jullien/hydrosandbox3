// A fake bridge connection for tests: channels advertised by hand, each subscribeChannel counted,
// messages encoded to CDR with the channel's own schema and sent to the subscriptions of the channel.
// Use: `vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }))`.
import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageWriter } from '@foxglove/rosmsg2-serialization';
import type { Channel } from '@foxglove/ws-protocol';

type Listener = (arg: any) => void;
type State = { connected: boolean; url: string };

function createFakeBridge() {
    const channels = new Map<number, Channel>();
    const services = new Map<number, { id: number; name: string; type: string }>();
    const listeners: Record<string, Set<Listener>> = {};
    const states = new Set<(s: State) => void>();
    const subscriptions = new Map<number, number>(); // subscription id -> channel id
    let state: State = { connected: false, url: '' };
    let nextSubscription = 1;
    let nextChannel = 1;
    /** Each subscribeChannel call, by topic, in order. */
    const subscribed: string[] = [];
    const serviceCalls: string[] = [];
    /** Each callService call with its request, in order. */
    const serviceRequests: { name: string; request: unknown }[] = [];
    let serviceReply: () => Promise<unknown> = () => Promise.resolve({ success: true, message: '' });
    let nextService = 1;

    const emit = (event: string, arg: unknown) => listeners[event]?.forEach((cb) => cb(arg));

    return {
        // The part of rosConnection that the page uses.
        getChannels: () => channels,
        getServices: () => services,
        on(event: string, cb: Listener) {
            (listeners[event] ??= new Set()).add(cb);
            return () => listeners[event].delete(cb);
        },
        subscribe(cb: (s: State) => void) {
            states.add(cb);
            cb(state);
            return () => states.delete(cb);
        },
        subscribeChannel(channelId: number): number {
            const id = nextSubscription++;
            subscriptions.set(id, channelId);
            subscribed.push(channels.get(channelId)?.topic ?? `#${channelId}`);
            return id;
        },
        unsubscribeChannel(subscriptionId: number) {
            subscriptions.delete(subscriptionId);
        },
        callService(name: string, request: unknown = {}) {
            serviceCalls.push(name);
            serviceRequests.push({ name, request });
            return serviceReply();
        },
        getParameters() {},
        setParameters() {},

        // The test side.
        subscribed,
        serviceCalls,
        serviceRequests,
        /** The reply of each call from now on (a success with no message until this is set). */
        setServiceReply(reply: () => Promise<unknown>) {
            serviceReply = reply;
        },
        advertiseService(name: string, type: string) {
            const service = { id: nextService++, name, type };
            services.set(service.id, service);
            emit('advertiseServices', [service]);
        },
        /** The topics with a subscription now. */
        active(): string[] {
            return [...subscriptions.values()].map((id) => channels.get(id)?.topic ?? `#${id}`).sort();
        },
        setConnected(connected: boolean) {
            if (!connected) {
                channels.clear();
                services.clear();
                subscriptions.clear();
            }
            state = { connected, url: connected ? 'ws://fake:8865' : '' };
            states.forEach((cb) => cb(state));
        },
        advertise(topic: string, schemaName: string, schema: string): Channel {
            const channel: Channel = { id: nextChannel++, topic, encoding: 'cdr', schemaName, schemaEncoding: 'ros2msg', schema };
            channels.set(channel.id, channel);
            emit('advertise', [channel]);
            return channel;
        },
        /** An event of the connection (`parameterValues`, ...) to its listeners. */
        emitEvent: emit,
        /** One message of `topic`, encoded with its schema, to each subscription of its channel. */
        publish(topic: string, message: unknown) {
            const channel = [...channels.values()].find((c) => c.topic === topic);
            if (!channel) throw new Error(`no channel ${topic}`);
            const data = new MessageWriter(parseMessageDefinition(channel.schema, { ros2: true })).writeMessage(message);
            for (const [subscriptionId, channelId] of subscriptions) {
                if (channelId === channel.id) emit('message', { subscriptionId, timestamp: 0n, data: new DataView(data.buffer, data.byteOffset, data.byteLength) });
            }
        },
        reset() {
            subscribed.length = 0;
            serviceCalls.length = 0;
            serviceRequests.length = 0;
            serviceReply = () => Promise.resolve({ success: true, message: '' });
            nextChannel = 1;
            this.setConnected(false);
        },
    };
}

export const fakeBridge = createFakeBridge();
