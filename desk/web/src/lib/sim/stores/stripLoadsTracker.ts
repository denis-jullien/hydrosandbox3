import { get, writable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import { rosConnection } from '$lib/stores/ros-connection';
import { StructuralRecorder, type Calibration, type LoadFrame } from '$lib/sim/stripLoads';
import { LOADS_TOPIC, structuralSample, type ViewLoadsMsg } from '$lib/vessel/viewLoads';
import { vesselScene } from '$lib/vessel/scene';

export const loadFramePreview = writable({ show: false, wing: '' });
function createStripLoadsTracker() {
    const recorder = new StructuralRecorder();
    const state = () => ({ wing: recorder.wing.snapshot, vessel: recorder.vessel.snapshot,
        calibrations: recorder.calibrations, latest: recorder.latest, rejected: recorder.rejected,
        wingCases: recorder.wing.cases().length, vesselCases: recorder.vessel.cases().length });
    const { subscribe, set } = writable(state());
    let consumers = 0;
    let stop: (() => void) | null = null;
    const publish = () => set(state());
    const reset = () => { recorder.reset(); publish(); };
    return {
        subscribe, reset,
        envelope: (frame: LoadFrame) => recorder[frame],
        setCalibration(link: string, calibration: Calibration): boolean {
            const accepted = recorder.setCalibration(link, calibration);
            if (accepted) publish();
            return accepted;
        },
        acquire(): () => void {
            if (consumers++ === 0) {
                const offConnection = rosConnection.subscribe((state) => {
                    if (!state.connected) { recorder.reset(true); publish(); }
                });
                const offTopics = watchTopics((topic) => topic === LOADS_TOPIC, (_topic, message: ViewLoadsMsg) => {
                    const lattice = get(vesselScene).vessel?.scene.lattice;
                    if (!lattice || !message.strip_wrench.length) return;       // no craft yet, or step 0
                    const sample = structuralSample(lattice, message);
                    if (sample) recorder.accept(sample);
                    else recorder.rejected++;
                    publish();
                });
                stop = () => { offTopics(); offConnection(); recorder.reset(true); publish(); };
            }
            let released = false;
            return () => { if (!released) { released = true; if (--consumers === 0) { stop?.(); stop = null; } } };
        },
    };
}
export const stripLoadsTracker = createStripLoadsTracker();
