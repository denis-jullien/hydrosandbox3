// Keeping a node's ROS parameters in sync through the bridge's parameter capability: re-listing
// while a node has not declared its parameters yet (a controller declares them only once its
// strategy is built), coalescing writes, and merging a listing with local optimistic writes.

export const RELIST_PERIOD_MS = 2000;
export const WRITE_PERIOD_MS = 100;
export const RELIST_AFTER_WRITE_MS = 500;

/** Calls `request` every `period` ms while `update` says connected with an empty list. */
export function relistWhileEmpty(request: () => void, period = RELIST_PERIOD_MS) {
    let timer: ReturnType<typeof setInterval> | null = null;
    const stop = () => {
        if (timer !== null) clearInterval(timer);
        timer = null;
    };
    return {
        update(connected: boolean, empty: boolean) {
            if (!connected || !empty) stop();
            else if (timer === null) timer = setInterval(request, period);
        },
        stop,
    };
}

/** Coalesces parameter writes: the first goes out at once, later ones at most every `period` ms
 *  carrying the latest value per name; `relist` fires once, `relistDelay` ms after the last send
 *  of a burst, to confirm what the node holds. */
export function createThrottledWriter<V = number>(
    send: (params: { name: string; value: V }[]) => void,
    relist: () => void,
    period = WRITE_PERIOD_MS,
    relistDelay = RELIST_AFTER_WRITE_MS,
) {
    const pending = new Map<string, V>();
    let sendTimer: ReturnType<typeof setTimeout> | null = null;
    let relistTimer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
        send([...pending].map(([name, value]) => ({ name, value })));
        pending.clear();
        if (relistTimer !== null) clearTimeout(relistTimer);
        relistTimer = setTimeout(() => {
            relistTimer = null;
            relist();
        }, relistDelay);
        sendTimer = setTimeout(() => {
            sendTimer = null;
            if (pending.size > 0) flush();
        }, period);
    };
    return {
        write(name: string, value: V) {
            pending.set(name, value);
            if (sendTimer === null) flush();
        },
        dispose() {
            if (sendTimer !== null) clearTimeout(sendTimer);
            if (relistTimer !== null) clearTimeout(relistTimer);
            sendTimer = relistTimer = null;
            pending.clear();
        },
    };
}

/** Merges a listed snapshot into the local setpoints: a setpoint written after the answered
 *  list request went out keeps its local (optimistic) value — the reply predates that write. */
export function mergeListed<T extends { name: string; value: unknown }>(
    listed: T[], local: T[], writtenAt: Map<string, number>, requestedAt: number,
): T[] {
    const localByName = new Map(local.map((s) => [s.name, s]));
    return listed.map((s) => {
        const mine = localByName.get(s.name);
        return mine && (writtenAt.get(s.name) ?? -1) > requestedAt ? { ...s, value: mine.value } : s;
    });
}
