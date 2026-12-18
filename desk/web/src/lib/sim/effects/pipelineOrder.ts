// The post chain's order (spec 2026-09-27-scene-polish-design.md), one source for RenderPipeline:
// N8AO on the vessel before the atmosphere's haze (the aerial perspective, which also paints the sky); TRAA resolves the jittered scene (with the haze and
// the clouds) before the spray, which renders unjittered on its own and is composited after; bloom on
// the final HDR image; the tier's FXAA / SMAA only without TRAA.
export type Stage = 'scene' | 'ao' | 'aerial' | 'clouds' | 'underwater' | 'traa' | 'fluid' | 'bloom' | 'tonemap' | 'fxaa' | 'smaa';

export function pipelineOrder(
    f: { ao: boolean; traa: boolean; bloom: boolean },
    o: { clouds: boolean; fluid: boolean; aa: 'fxaa' | 'smaa' },
): Stage[] {
    const s: Stage[] = ['scene'];
    if (f.ao) s.push('ao');
    s.push('aerial');
    if (o.clouds) s.push('clouds');
    s.push('underwater');                    // always built; skipped at runtime while above the water
    if (f.traa) s.push('traa');
    if (o.fluid) s.push('fluid');
    if (f.bloom) s.push('bloom');
    s.push('tonemap');
    if (!f.traa) s.push(o.aa);
    return s;
}

/** The features that shape the post chain (a change rebuilds it); the reflection is its own pass and
 *  specular AA a water uniform, so switching them keeps the chain (each rebuild strands a little
 *  memory in takram's sky node). */
export const pipelineKey = (f: { bloom: boolean; traa: boolean; ao: boolean; [other: string]: boolean }): string => `${+f.bloom}${+f.traa}${+f.ao}`;
