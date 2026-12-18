// What the 3D viewer shows once its checks resolve: the WebGPU check ('checking', 'ok' or the reason it
// failed) and the takram atmosphere runtime (null when it could not load — a chunk that failed to
// download, e.g. a dev server that re-optimized its dependencies, or a dependency upgrade breaking it).
// There is no other sky: without the runtime the viewer says so instead of drawing the scene.
export type ViewerState = 'checking' | 'webgpu-missing' | 'sky-failed' | 'scene';

export function viewerState(gpu: string, atmosphere: object | null): ViewerState {
    if (gpu === 'checking') return 'checking';
    if (gpu !== 'ok') return 'webgpu-missing';
    return atmosphere ? 'scene' : 'sky-failed';
}
