// watchTopics — subscribe every channel whose topic matches (advertised now or later, across
// reconnects), decode its CDR messages with the channel's own schema and hand them over (a handler
// returning false drops that channel until a reconnect). The connection's refcounted
// subscribeChannel lets several watchers share a channel.

import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageReader } from '@foxglove/rosmsg2-serialization';
import type { Channel } from '@foxglove/ws-protocol';
import { rosConnection } from '$lib/stores/ros-connection';

export type TopicHandler = (topic: string, message: any, channel: Channel) => void | false;

export function watchTopics(match: (topic: string) => boolean, onMessage: TopicHandler): () => void {
    const bySubscription = new Map<number, { channel: Channel; reader: MessageReader }>();
    const byChannel = new Map<number, number>();
    const dropped = new Set<number>();
    let offs: Array<() => void> = [];

    function add(channel: Channel) {
        if (!match(channel.topic) || byChannel.has(channel.id) || dropped.has(channel.id)) return;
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
        for (const channel of rosConnection.getChannels().values()) add(channel);
        offs.push(rosConnection.on('advertise', (channels) => channels.forEach(add)));
        offs.push(rosConnection.on('unadvertise', (ids) => {
            for (const id of ids) {
                const subscriptionId = byChannel.get(id);
                if (subscriptionId === undefined) continue;
                rosConnection.unsubscribeChannel(subscriptionId);
                bySubscription.delete(subscriptionId);
                byChannel.delete(id);
            }
        }));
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

    function stop() {
        for (const subscriptionId of bySubscription.keys()) rosConnection.unsubscribeChannel(subscriptionId);
        bySubscription.clear();
        byChannel.clear();
        dropped.clear();
        offs.forEach((off) => off());
        offs = [];
    }

    const offConnection = rosConnection.subscribe((state) => {
        stop();
        if (state.connected) start();
    });
    return () => {
        offConnection();
        stop();
    };
}
