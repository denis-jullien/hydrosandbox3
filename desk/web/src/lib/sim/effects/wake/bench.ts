// Dev probe (?wakeprof): GPU time of a kernel list, by the difference of two batch sizes (the fixed
// submit latency cancels). Run with the render loop paused (renderer.setAnimationLoop(null)): the page
// stops drawing — reload it afterwards.
/* eslint-disable @typescript-eslint/no-explicit-any */

/** Milliseconds per run of `kernels` (the median of 3 measurements of `reps` extra runs). */
export async function timeKernels(renderer: any, kernels: any[], reps = 100): Promise<number> {
    const device = renderer.backend.device;
    const run = async (r: number) => {
        const t0 = performance.now();
        for (let i = 0; i < r; i++) renderer.compute(kernels);
        await device.queue.onSubmittedWorkDone();
        return performance.now() - t0;
    };
    await run(4);
    const m: number[] = [];
    for (let t = 0; t < 3; t++) { const a = await run(4), b = await run(4 + reps); m.push((b - a) / reps); }
    return m.sort((x, y) => x - y)[1];
}
