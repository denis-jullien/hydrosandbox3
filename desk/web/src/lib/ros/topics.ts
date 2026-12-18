// watchTopics — subscribe every channel whose topic (and channel: its schema name) matches
// (advertised now or later, across reconnects), decode its CDR messages with the channel's own schema
// and hand them over (a handler returning false drops that channel until a reconnect). `rescan()` of
// the returned stop applies a changed match to the channels of now: it subscribes the channels that
// match now and unsubscribes those that do not. The connection's refcounted subscribeChannel lets
// several watchers share a channel.

import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageReader } from '@foxglove/rosmsg2-serialization';
import type { Channel } from '@foxglove/ws-protocol';
import { rosConnection } from '$lib/stores/ros-connection';

export type TopicHandler = (topic: string, message: any, channel: Channel) => void | false;
export type TopicMatch = (topic: string, channel: Channel) => boolean;
export type TopicWatch = (() => void) & { rescan(): void };

/** The message type of a channel as `<package>/<Name>` (the bridge gives `<package>/msg/<Name>`). */
export const messageType = (channel: Pick<Channel, 'schemaName'>): string => channel.schemaName.replace('/msg/', '/');

export function watchTopics(match: TopicMatch, onMessage: TopicHandler): TopicWatch {
    const bySubscription = new Map<number, { channel: Channel; reader: MessageReader }>();
    const byChannel = new Map<number, number>();
    const dropped = new Set<number>();
    let offs: Array<() => void> = [];
    let live = false;

    function add(channel: Channel) {
        if (!match(channel.topic, channel) || byChannel.has(channel.id) || dropped.has(channel.id)) return;
        let reader: MessageReader;
        try {
            reader = new MessageReader(parseMessageDefinition(channel.schema, { ros2: true }));
        } catch (e) {
            console.warn(`[watchTopics] schema parse failed for ${channel.topic}:`, e);
            return;
        }
        const subscriptionId = rosConnection.subscribeChannel(channel.id);
        bySubscription.set(subscriptionId, { channel, reader });
        byChannel.set(channel.id, subscriptionId);
    }

    function start() {
        live = true;
        for (const channel of rosConnection.getChannels().values()) add(channel);
        offs.push(rosConnection.on('advertise', (channels) => channels.forEach(add)));
        offs.push(rosConnection.on('unadvertise', (ids) => ids.forEach(drop)));
        offs.push(rosConnection.on('message', (event) => {
            const sub = bySubscription.get(event.subscriptionId);
            if (!sub) return;
            let message: unknown;
            try {
                message = sub.reader.readMessage(event.data);
            } catch (e) {
                console.warn(`[watchTopics] decode failed for ${sub.channel.topic}:`, e);
                return;
            }
            try {
                if (onMessage(sub.channel.topic, message, sub.channel) === false) {
                    rosConnection.unsubscribeChannel(event.subscriptionId);
                    bySubscription.delete(event.subscriptionId);
                    byChannel.delete(sub.channel.id);
                    dropped.add(sub.channel.id);
                }
            } catch (e) {
                console.warn(`[watchTopics] handler failed for ${sub.channel.topic}:`, e);
            }
        }));
    }

    function drop(channelId: number) {
        const subscriptionId = byChannel.get(channelId);
        if (subscriptionId === undefined) return;
        rosConnection.unsubscribeChannel(subscriptionId);
        bySubscription.delete(subscriptionId);
        byChannel.delete(channelId);
    }

    function rescan() {
        if (!live) return;
        for (const { channel } of [...bySubscription.values()]) if (!match(channel.topic, channel)) drop(channel.id);
        for (const channel of rosConnection.getChannels().values()) add(channel);
    }

    function stop() {
        for (const subscriptionId of bySubscription.keys()) rosConnection.unsubscribeChannel(subscriptionId);
        bySubscription.clear();
        byChannel.clear();
        dropped.clear();
        offs.forEach((off) => off());
        offs = [];
        live = false;
    }

    const offConnection = rosConnection.subscribe((state) => {
        stop();
        if (state.connected) start();
    });
    return Object.assign(() => {
        offConnection();
        stop();
    }, { rescan });
}
