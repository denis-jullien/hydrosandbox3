// @vitest-environment happy-dom
import { expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { Group, AxesHelper } from 'three';
import { writable } from 'svelte/store';

const connection = writable({ connected: true });
const handlers = vi.hoisted(() => ({ topic: null as null | ((topic: string, message: any) => void) }));
vi.mock('$lib/ros/topics', () => ({ watchTopics: (_match: unknown, handler: typeof handlers.topic) => {
    handlers.topic = handler; return () => { handlers.topic = null; };
} }));
vi.mock('$lib/stores/ros-connection', () => ({ rosConnection: { subscribe: (fn: any) => connection.subscribe(fn) } }));
const vessel = vi.hoisted(() => ({ lattice: null as any }));
vi.mock('$lib/vessel/scene', () => ({ vesselScene: { subscribe: (fn: any) => { fn({ vessel: { scene: { lattice: vessel.lattice } } }); return () => {}; } } }));
import WingStripLoads from './WingStripLoads.svelte';
import { LOADS_TOPIC } from '$lib/vessel/viewLoads';
import { loadsLattice, loadsMessage } from '$lib/vessel/testing/viewLoads';
import WingLoadFrames from '$lib/vessel/WingLoadFrames.svelte';

const names = ['main', 'elevator_centre', 'elevator_port', 'elevator_stbd'];
vessel.lattice = loadsLattice(names);
function send() {
    handlers.topic?.(LOADS_TOPIC, loadsMessage(names.length, { force: (i) => [1, 2, 3 + i] }));
    flushSync();
}

it('shows all three elevator sections with shared scale and keeps CAD setup folded away', () => {
    const target=document.body.appendChild(document.createElement('div'));
    const panel=mount(WingStripLoads,{target,props:{open:true}});
    const link=new Group();
    const axesComponent=mount(WingLoadFrames,{target,props:{vessel:{links:{elevator_centre_frame:link},scene:{lattice:vessel.lattice}} as any}});
    flushSync();send();
    expect([...target.querySelectorAll('figure')].map((f)=>f.getAttribute('aria-label'))).toEqual(['Port elevator loads','Centre elevator loads','Starboard elevator loads']);
    expect(target.querySelector('select[aria-label="Wing"]')).toBeNull();
    expect(target.querySelector('select[aria-label="Load frame"]')).toBeNull();
    expect(target.querySelector('select[aria-label="CSV export type"]')).toBeNull();
    expect(target.textContent).toContain('The plots share a vertical scale');
    const components=target.querySelector('[role="group"][aria-label="Force component"]')!;
    expect(components.querySelectorAll('button')).toHaveLength(4);
    const fx=[...components.querySelectorAll('button')].find((b)=>b.textContent==='Fx')!;
    fx.click();flushSync();expect(fx.getAttribute('aria-pressed')).toBe('true');
    expect(target.querySelector('details')?.open).toBe(false);
    const show=[...target.querySelectorAll('label')].find((l)=>l.textContent?.includes('Show selected datum'))!.querySelector('input')!;
    show.click();flushSync();
    const axes=link.children.find((c)=>c instanceof AxesHelper)!;
    expect(axes.position.toArray()).toEqual([-1,0,1]);
    const origin=target.querySelector<HTMLInputElement>('input[aria-label="Origin X (m)"]')!;
    origin.value='1';origin.dispatchEvent(new Event('input',{bubbles:true}));
    const yaw=target.querySelector<HTMLInputElement>('input[aria-label="Yaw (°)"]')!;
    yaw.value='90';yaw.dispatchEvent(new Event('input',{bubbles:true}));flushSync();
    [...target.querySelectorAll('button')].find((b)=>b.textContent?.includes('Apply datum'))!.click();flushSync();
    expect(axes.position.toArray()).toEqual([0,0,1]);
    expect(axes.quaternion.z).toBeCloseTo(Math.SQRT1_2);
    unmount(axesComponent);unmount(panel);target.remove();
});

it('exports the same fixed analysis archive regardless of the plotted component', async () => {
    vi.useFakeTimers({toFake:['setTimeout','clearTimeout']});
    const blobs:Blob[]=[];
    class DownloadURL extends URL {
        static createObjectURL(blob:Blob){blobs.push(blob);return 'blob:analysis-test';}
        static revokeObjectURL(){}
    }
    vi.stubGlobal('URL',DownloadURL);
    const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
    const target=document.body.appendChild(document.createElement('div'));
    const panel=mount(WingStripLoads,{target,props:{open:true}});
    try {
        flushSync();send();
        const download=[...target.querySelectorAll('button')].find((b)=>b.textContent==='Export analysis')!;
        download.click();flushSync();
        const fx=[...target.querySelectorAll<HTMLButtonElement>('[role="group"] button')].find((b)=>b.textContent==='Fx')!;
        fx.click();flushSync();download.click();flushSync();
        expect(blobs).toHaveLength(2);expect(blobs[0].type).toBe('application/zip');
        expect(new Uint8Array(await blobs[0].arrayBuffer())).toEqual(new Uint8Array(await blobs[1].arrayBuffer()));
        expect(target.querySelector('[role="alert"]')).toBeNull();
    } finally {
        unmount(panel);target.remove();vi.runAllTimers();vi.useRealTimers();click.mockRestore();vi.unstubAllGlobals();
    }
});
