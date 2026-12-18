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
import WingStripLoads from './WingStripLoads.svelte';
import WingLoadFrames from '$lib/vessel/WingLoadFrames.svelte';

function send() {
    const names=['main','elevator_C','elevator_P','elevator_S'];
    handlers.topic?.('/fcs/structural_loads', { data: JSON.stringify({ schema:'fcs.structural_loads.v1',epoch:'1',time_s:1,
        frames:names.map((wing_link)=>({wing_link,frame_id:`${wing_link}/default`,datum_link_m:[4,5,6],origin_body_m:[4,5,6],rotation_to_body:[[1,0,0],[0,1,0],[0,0,1]]})),
        strips:names.map((wing_link,i)=>({panel_index:i,strip_index:0,wing_link,s_start_m:0,s_end_m:1,a_m:[0,0,0],b_m:[0,1,0],reference_m:[0,0.5,0],valid:true,force_N:[1,2,3+i],moment_at_reference_Nm:[4,5,6]})) }) });
    flushSync();
}

it('shows all three elevator sections with shared scale and keeps CAD setup folded away', () => {
    const target=document.body.appendChild(document.createElement('div'));
    const panel=mount(WingStripLoads,{target,props:{open:true}});
    const link=new Group();
    const axesComponent=mount(WingLoadFrames,{target,props:{vessel:{links:{elevator_C:link}} as any}});
    flushSync();send();
    expect([...target.querySelectorAll('figure')].map((f)=>f.getAttribute('aria-label'))).toEqual(['Port elevator loads','Centre elevator loads','Starboard elevator loads']);
    expect(target.querySelector('select[aria-label="Wing"]')).toBeNull();
    expect(target.querySelector('select[aria-label="Load frame"]')).toBeNull();
    expect(target.querySelector('select[aria-label="CSV export type"]')).toBeNull();
    expect(target.textContent).toContain('All three plots share a vertical scale');
    const components=target.querySelector('[role="group"][aria-label="Force component"]')!;
    expect(components.querySelectorAll('button')).toHaveLength(4);
    const fx=[...components.querySelectorAll('button')].find((b)=>b.textContent==='Fx')!;
    fx.click();flushSync();expect(fx.getAttribute('aria-pressed')).toBe('true');
    expect(target.querySelector('details')?.open).toBe(false);
    const show=[...target.querySelectorAll('label')].find((l)=>l.textContent?.includes('Show selected datum'))!.querySelector('input')!;
    show.click();flushSync();
    const axes=link.children.find((c)=>c instanceof AxesHelper)!;
    expect(axes.position.toArray()).toEqual([4,5,6]);
    const origin=target.querySelector<HTMLInputElement>('input[aria-label="Origin X (m)"]')!;
    origin.value='1';origin.dispatchEvent(new Event('input',{bubbles:true}));
    const yaw=target.querySelector<HTMLInputElement>('input[aria-label="Yaw (°)"]')!;
    yaw.value='90';yaw.dispatchEvent(new Event('input',{bubbles:true}));flushSync();
    [...target.querySelectorAll('button')].find((b)=>b.textContent?.includes('Apply datum'))!.click();flushSync();
    expect(axes.position.toArray()).toEqual([5,5,6]);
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
