// The bridge both pages share — one connection, one parameter panel: `ros-view` (fcs-sandbox2)
// serves foxglove_bridge on 8865, the simulator standing in for the boat; `?port=` overrides it
// when it is a port number (1..65535) — anything else falls back to the default so the query
// cannot rewrite the host.

export const BRIDGE_PORT = 8865;

export function bridgeSocketUrl(href: string): string {
    const url = new URL(href);
    const asked = url.searchParams.get('port') ?? '';
    const port = /^\d{1,5}$/.test(asked) && +asked >= 1 && +asked <= 65535 ? +asked : BRIDGE_PORT;
    return `ws://${url.hostname}:${port}`;
}
