// src/lib/stores/ros-connection.ts
// Foxglove WebSocket connection manager with auto-reconnect and service call support.
import { writable } from 'svelte/store';
import { FoxgloveClient } from '@foxglove/ws-protocol';
import type {
    Channel,
    Service,
    ServerInfo,
    Parameter,
    SubscriptionId
} from '@foxglove/ws-protocol';
import { MessageReader, MessageWriter } from '@foxglove/rosmsg2-serialization';
import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { AssetRequests } from '$lib/ros/assets';
import { bridgeSocketUrl } from '$lib/ros/url';

export type { Channel, Service, SubscriptionId };

export interface RosConnectionState {
    connected: boolean;
    url: string;
}

// Callback types for event listeners
type ChannelCallback = (channels: Channel[]) => void;
type ServiceCallback = (services: Service[]) => void;
type MessageCallback = (event: { subscriptionId: number; timestamp: bigint; data: DataView }) => void;
type ServiceResponseCallback = (response: { serviceId: number; callId: number; encoding: string; data: DataView }) => void;
type ServiceFailureCallback = (event: { serviceId: number; callId: number; message: string }) => void;
type ParameterValuesCallback = (event: { parameters: Array<{ name: string; value: unknown; type?: string }>; id?: string }) => void;
type ConnectionGraphCallback = (event: {
    publishedTopics: Array<{ name: string; publisherIds: string[] }>;
    subscribedTopics: Array<{ name: string; subscriberIds: string[] }>;
    advertisedServices: Array<{ name: string; providerIds: string[] }>;
    removedTopics: string[];
    removedServices: string[];
}) => void;

// Event name → callback type mapping
interface EventMap {
    advertise: ChannelCallback;
    unadvertise: (ids: number[]) => void;
    advertiseServices: ServiceCallback;
    unadvertiseServices: (ids: number[]) => void;
    message: MessageCallback;
    serviceCallResponse: ServiceResponseCallback;
    serviceCallFailure: ServiceFailureCallback;
    parameterValues: ParameterValuesCallback;
    connectionGraphUpdate: ConnectionGraphCallback;
}

function createRosConnection() {
    const { subscribe, set } = writable<RosConnectionState>({
        connected: false,
        url: ''
    });

    let client: FoxgloveClient | null = null;
    let ws: WebSocket | null = null;
    let reconnectTimeout: ReturnType<typeof setTimeout> | null = null;
    let reconnectDelay = 2000;
    let currentUrl = '';
    let intentionalDisconnect = false;
    let serverCapabilities: string[] = [];

    // Channel & service maps
    const channels = new Map<number, Channel>();
    const services = new Map<number, Service>();
    const assetRequests = new AssetRequests();

    // De-duplicated subscriptions: foxglove-websocket's Python server
    // (client_state.add_subscription) rejects a 2nd subscribe to the
    // same channel from the same client, silently. We share one
    // subscriptionId per channel across all callers so multiple stores
    // can listen to e.g. /fcs/pose without colliding.
    // chan_id → { subId, refCount }
    const channelSubscriptions = new Map<number, { subId: SubscriptionId; refs: number }>();

    // Event listeners
    const advertiseListeners = new Set<ChannelCallback>();
    const unadvertiseListeners = new Set<(ids: number[]) => void>();
    const serviceAdvertiseListeners = new Set<ServiceCallback>();
    const serviceUnadvertiseListeners = new Set<(ids: number[]) => void>();
    const messageListeners = new Set<MessageCallback>();
    const serviceResponseListeners = new Set<ServiceResponseCallback>();
    const serviceFailureListeners = new Set<ServiceFailureCallback>();
    const parameterValuesListeners = new Set<ParameterValuesCallback>();
    const connectionGraphListeners = new Set<ConnectionGraphCallback>();

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const listenerSets: Record<string, Set<any>> = {
        advertise: advertiseListeners,
        unadvertise: unadvertiseListeners,
        advertiseServices: serviceAdvertiseListeners,
        unadvertiseServices: serviceUnadvertiseListeners,
        message: messageListeners,
        serviceCallResponse: serviceResponseListeners,
        serviceCallFailure: serviceFailureListeners,
        parameterValues: parameterValuesListeners,
        connectionGraphUpdate: connectionGraphListeners
    };

    function connect(url?: string) {
        if (!url) url = bridgeSocketUrl(typeof window !== 'undefined' ? window.location.href : 'http://localhost/');

        // Skip if already connected (or connecting) to the same URL
        if (url === currentUrl && ws && ws.readyState <= WebSocket.OPEN) {
            return;
        }

        currentUrl = url;
        intentionalDisconnect = false;
        set({ connected: false, url });

        // Clean up existing connection
        cleanup();

        console.log(`[ROS] Connecting to ${url}`);

        try {
            ws = new WebSocket(url, [FoxgloveClient.SUPPORTED_SUBPROTOCOL, 'foxglove.sdk.v1']);
        } catch (e) {
            console.error('[ROS] Failed to create WebSocket:', e);
            scheduleReconnect();
            return;
        }

        // A replaced client keeps its listeners, and its socket's `close` can land after the new
        // connection's serverInfo: every handler drops the events of a client that is no longer
        // the current one, so a stale close cannot wipe (or reconnect over) the live connection.
        const self = new FoxgloveClient({ ws: ws as unknown as import('@foxglove/ws-protocol').IWebSocket });
        client = self;

        self.on('open', () => {
            if (client !== self) return;
            console.log(`[ROS] WebSocket opened to ${url}`);
        });

        self.on('serverInfo', (info: ServerInfo) => {
            if (client !== self) return;
            console.log(`[ROS] Connected to ${info.name}, capabilities: ${info.capabilities?.join(', ')}`);
            serverCapabilities = info.capabilities ?? [];
            reconnectDelay = 2000; // Reset backoff on successful connect
            set({ connected: true, url: currentUrl });

            // Subscribe to connection graph if available
            if (serverCapabilities.includes('connectionGraph')) {
                self.subscribeConnectionGraph();
            }
        });

        self.on('advertise', (newChannels: Channel[]) => {
            if (client !== self) return;
            for (const ch of newChannels) {
                channels.set(ch.id, ch);
            }
            advertiseListeners.forEach(cb => cb(newChannels));
        });

        self.on('unadvertise', (ids: number[]) => {
            if (client !== self) return;
            for (const id of ids) {
                channels.delete(id);
            }
            unadvertiseListeners.forEach(cb => cb(ids));
        });

        self.on('fetchAssetResponse', (response) => {
            if (client !== self) return;
            assetRequests.settle(response);
        });

        self.on('advertiseServices', (newServices: Service[]) => {
            if (client !== self) return;
            for (const svc of newServices) {
                services.set(svc.id, svc);
            }
            serviceAdvertiseListeners.forEach(cb => cb(newServices));
        });

        self.on('unadvertiseServices', (ids: number[]) => {
            if (client !== self) return;
            for (const id of ids) {
                services.delete(id);
            }
            serviceUnadvertiseListeners.forEach(cb => cb(ids));
        });

        self.on('message', (event) => {
            if (client !== self) return;
            // event.data is ArrayBufferView; create DataView over the same buffer
            const buf = event.data as unknown as { buffer: ArrayBuffer; byteOffset: number; byteLength: number };
            const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
            messageListeners.forEach(cb => cb({
                subscriptionId: event.subscriptionId,
                timestamp: event.timestamp,
                data: dv
            }));
        });

        self.on('serviceCallResponse', (response) => {
            if (client !== self) return;
            const buf = response.data as unknown as { buffer: ArrayBuffer; byteOffset: number; byteLength: number };
            const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
            serviceResponseListeners.forEach(cb => cb({
                serviceId: response.serviceId,
                callId: response.callId,
                encoding: response.encoding,
                data: dv
            }));
        });

        self.on('serviceCallFailure', (event) => {
            if (client !== self) return;
            serviceFailureListeners.forEach(cb => cb({
                serviceId: event.serviceId,
                callId: event.callId,
                message: event.message
            }));
        });

        self.on('parameterValues', (event) => {
            if (client !== self) return;
            parameterValuesListeners.forEach(cb => cb({
                parameters: event.parameters as Array<{ name: string; value: unknown; type?: string }>,
                id: event.id
            }));
        });

        self.on('connectionGraphUpdate', (event) => {
            if (client !== self) return;
            connectionGraphListeners.forEach(cb => cb(event as unknown as Parameters<ConnectionGraphCallback>[0]));
        });

        self.on('error', (error: Error) => {
            if (client !== self) return;
            console.error('[ROS] Error:', error);
        });

        self.on('close', () => {
            if (client !== self) return;
            console.log('[ROS] Connection closed');
            channels.clear();
            services.clear();
            channelSubscriptions.clear();
            assetRequests.rejectAll('disconnected');
            set({ connected: false, url: currentUrl });

            if (!intentionalDisconnect) {
                scheduleReconnect();
            }
        });
    }

    function cleanup() {
        if (reconnectTimeout) {
            clearTimeout(reconnectTimeout);
            reconnectTimeout = null;
        }
        if (ws) {
            try { ws.close(); } catch { /* ignore */ }
            ws = null;
        }
        client = null;
        channels.clear();
        services.clear();
        channelSubscriptions.clear();
        assetRequests.rejectAll('disconnected');
    }

    function scheduleReconnect() {
        if (reconnectTimeout || intentionalDisconnect) return;

        console.log(`[ROS] Reconnecting in ${reconnectDelay / 1000}s...`);
        reconnectTimeout = setTimeout(() => {
            reconnectTimeout = null;
            // Exponential backoff: 2s → 4s → 8s → 10s max
            reconnectDelay = Math.min(reconnectDelay * 2, 10000);
            connect(currentUrl);
        }, reconnectDelay);
    }

    function disconnect() {
        intentionalDisconnect = true;
        cleanup();
        set({ connected: false, url: '' });
    }

    // Service call helper: find service by name, send request, return promise
    let nextCallId = 1;

    function callService<T = unknown>(
        serviceName: string,
        request: Record<string, unknown> = {}
    ): Promise<T> {
        return new Promise((resolve, reject) => {
            if (!client) {
                reject(new Error('Not connected'));
                return;
            }

            // Find service by name
            let serviceEntry: Service | undefined;
            for (const svc of services.values()) {
                if (svc.name === serviceName) {
                    serviceEntry = svc;
                    break;
                }
            }

            if (!serviceEntry) {
                reject(new Error(`Service ${serviceName} not found`));
                return;
            }

            const callId = nextCallId++;
            const encoding = serviceEntry.request?.encoding ?? 'cdr';

            let data: Uint8Array;
            if (encoding === 'cdr') {
                try {
                    const schema = serviceEntry.request?.schema ?? '';
                    const schemaEncoding = serviceEntry.request?.schemaEncoding ?? 'ros2msg';
                    const msgDef = parseMessageDefinition(schema, { ros2: schemaEncoding !== 'ros2msg' ? false : true });
                    const writer = new MessageWriter(msgDef);
                    data = writer.writeMessage(request);
                } catch (e) {
                    reject(new Error(`Failed to encode CDR request: ${e}`));
                    return;
                }
            } else {
                data = new TextEncoder().encode(JSON.stringify(request));
            }

            // Build response decoder lazily
            let responseReader: MessageReader | null = null;
            if (encoding === 'cdr' && serviceEntry.response?.schema) {
                try {
                    const respSchema = serviceEntry.response.schema;
                    const respSchemaEncoding = serviceEntry.response.schemaEncoding ?? 'ros2msg';
                    const respMsgDef = parseMessageDefinition(respSchema, { ros2: respSchemaEncoding !== 'ros2msg' ? false : true });
                    responseReader = new MessageReader(respMsgDef);
                } catch (e) {
                    reject(new Error(`Failed to parse response schema: ${e}`));
                    return;
                }
            }

            const onResponse: ServiceResponseCallback = (response) => {
                if (response.callId === callId) {
                    serviceResponseListeners.delete(onResponse);
                    serviceFailureListeners.delete(onFailure);
                    try {
                        if (responseReader) {
                            const decoded = responseReader.readMessage(response.data);
                            resolve(decoded as T);
                        } else if (response.encoding === 'cdr') {
                            // CDR response with no/empty schema (e.g. std_srvs/srv/Empty)
                            resolve({} as T);
                        } else {
                            const bytes = new Uint8Array(response.data.buffer, response.data.byteOffset, response.data.byteLength);
                            const text = new TextDecoder().decode(bytes).trim();
                            resolve((text ? JSON.parse(text) : {}) as T);
                        }
                    } catch (e) {
                        reject(new Error(`Failed to decode service response: ${e}`));
                    }
                }
            };

            const onFailure: ServiceFailureCallback = (event) => {
                if (event.callId === callId) {
                    serviceResponseListeners.delete(onResponse);
                    serviceFailureListeners.delete(onFailure);
                    reject(new Error(event.message));
                }
            };

            serviceResponseListeners.add(onResponse);
            serviceFailureListeners.add(onFailure);

            client.sendServiceCallRequest({
                serviceId: serviceEntry.id,
                callId,
                encoding,
                data: new DataView(data.buffer, data.byteOffset, data.byteLength)
            });
        });
    }

    function on<K extends keyof EventMap>(event: K, cb: EventMap[K]): () => void {
        const s = listenerSets[event];
        if (s) {
            s.add(cb);
            return () => { s.delete(cb); };
        }
        return () => {};
    }

    return {
        subscribe,
        connect,
        disconnect,
        callService,
        on,

        getClient: () => client,
        getChannels: () => channels,
        getServices: () => services,
        getCapabilities: () => serverCapabilities,

        // Subscribe/unsubscribe to foxglove channels (de-duplicated:
        // foxglove-websocket's Python server rejects a second subscribe
        // to the same channel from the same client, so we share one
        // subId across all callers and refcount the lifecycle).
        subscribeChannel(channelId: number): SubscriptionId {
            if (!client) throw new Error('Not connected');
            const existing = channelSubscriptions.get(channelId);
            if (existing !== undefined) {
                existing.refs++;
                return existing.subId;
            }
            const subId = client.subscribe(channelId);
            channelSubscriptions.set(channelId, { subId, refs: 1 });
            return subId;
        },

        unsubscribeChannel(subId: SubscriptionId) {
            if (!client) return;
            // Find the channel entry by subId and decrement refcount.
            for (const [chanId, entry] of channelSubscriptions) {
                if (entry.subId === subId) {
                    entry.refs--;
                    if (entry.refs <= 0) {
                        client.unsubscribe(subId);
                        channelSubscriptions.delete(chanId);
                    }
                    return;
                }
            }
        },

        /** One asset through the bridge's `assets` capability (a URI on its allowlist). */
        fetchAsset(uri: string): Promise<Uint8Array> {
            if (!client) return Promise.reject(new Error(`${uri}: not connected`));
            if (!serverCapabilities.includes('assets')) {
                return Promise.reject(new Error(`${uri}: the bridge has no 'assets' capability`));
            }
            const { id, promise } = assetRequests.open(uri);
            client.fetchAsset(uri, id);
            return promise;
        },

        // Parameter protocol
        getParameters(names: string[], id?: string) {
            if (client) client.getParameters(names, id);
        },

        setParameters(params: Parameter[]) {
            if (client) client.setParameters(params);
        },

        subscribeParameterUpdates(names: string[]) {
            if (client) client.subscribeParameterUpdates(names);
        },

        unsubscribeParameterUpdates(names: string[]) {
            if (client) client.unsubscribeParameterUpdates(names);
        }
    };
}

export const rosConnection = createRosConnection();
