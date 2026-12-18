// Disable SSR for the entire app — this is a dashboard with browser-only
// dependencies (Three.js, foxglove ws-protocol, uplot) that cannot run on the server.
export const ssr = false;
