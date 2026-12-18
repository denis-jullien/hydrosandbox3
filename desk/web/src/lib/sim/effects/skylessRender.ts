// The water's refraction prepass and its mirror draw the scene without the sky: neither uses those pixels
// (where the prepass sees no geometry the water takes its depth colour, where the mirror sees none its
// environment), and takram's sky is a full-screen atmosphere shader — ≈ half of each pass at 2282×1352.

interface SkyScene { background: unknown; backgroundNode?: unknown }
export interface HeldSky { background: unknown; backgroundNode: unknown }

/** The sky off (background and backgroundNode), what it was returned to put back. */
export function holdSky(scene: SkyScene): HeldSky {
    const held = { background: scene.background, backgroundNode: scene.backgroundNode ?? null };
    scene.background = null;
    scene.backgroundNode = null;
    return held;
}

export function restoreSky(scene: SkyScene, held: HeldSky): void {
    scene.background = held.background;
    scene.backgroundNode = held.backgroundNode;
}

/** `render` with the sky off, put back after (even on a throw). */
export function renderWithoutSky(scene: SkyScene, render: () => void): void {
    const held = holdSky(scene);
    try {
        render();
    } finally {
        restoreSky(scene, held);
    }
}

/** `render` with these objects hidden, each put back to its own visibility after (even on a throw). The
 *  refraction prepass hides the water (it samples the pass) and the terrain: rays through the water never
 *  reach terrain above it, and the terrain discards itself below it (terrain/material.ts). */
export function renderHiding(objects: readonly ({ visible: boolean } | null | undefined)[], render: () => void): void {
    const shown = objects.filter((o): o is { visible: boolean } => !!o);
    const was = shown.map((o) => o.visible);
    for (const o of shown) o.visible = false;
    try {
        render();
    } finally {
        shown.forEach((o, i) => (o.visible = was[i]));
    }
}
