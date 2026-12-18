<!--
  PlotLiveControls — the toolbar's plot controls: the state chip (● Live, or ⏸ Paused · Resume; a click
  pauses or resumes), the live window (10 / 30 / 60 s, and a wheel-zoomed one as its own chip), End back
  to live (not while typing in a field), and the bridge connection as its own indicator.
-->
<script lang="ts">
    import { Pause } from '@lucide/svelte';
    import { plotView, WINDOWS } from './plotView';

    let { connected }: { connected: boolean } = $props();

    const custom = $derived(!(WINDOWS as readonly number[]).includes($plotView.window));
    const windowLabel = (s: number) => (s < 10 ? s.toFixed(1).replace(/\.0$/, '') : s.toFixed(0));

    function onkeydown(e: KeyboardEvent): void {
        if (e.key !== 'End' || e.defaultPrevented) return;
        const t = e.target as HTMLElement | null;
        if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
        plotView.resume();
    }
    const windowClass = (on: boolean) =>
        `h-6 rounded border px-1.5 text-[11px] ${on ? 'border-slate-300 bg-white font-bold shadow-sm' : 'border-transparent text-slate-500 hover:text-slate-800'}`;
</script>

<svelte:window {onkeydown} />

<span data-connection class="flex items-center gap-1 text-xs {connected ? 'text-slate-600' : 'font-medium text-red-700'}"
    title={connected ? 'Connected to the bridge' : 'Not connected to the bridge'}>
    <span class="h-2 w-2 rounded-full {connected ? 'bg-emerald-500' : 'border border-red-500'}"></span>
    {connected ? 'Connected' : 'Disconnected'}
</span>
<button type="button" data-live-chip onclick={() => ($plotView.live ? plotView.pause() : plotView.resume())}
    title={$plotView.live ? 'Plots following the newest data — click to pause' : 'Plots paused on history — back to live (End, or double-click a plot)'}
    class="flex h-7 items-center gap-1.5 rounded border px-2 text-xs font-medium {$plotView.live
        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
        : 'border-amber-300 bg-amber-50 text-amber-800'}">
    {#if $plotView.live}
        <span class="h-2 w-2 rounded-full bg-emerald-500"></span> Live
    {:else}
        <Pause class="h-3 w-3" /> Paused <span class="text-amber-600">·</span> <span class="underline">Resume</span>
    {/if}
</button>
{#if $plotView.live}
    {#each WINDOWS as s (s)}
        <button type="button" onclick={() => plotView.setWindow(s)} aria-current={$plotView.window === s}
            class={windowClass($plotView.window === s)}>{s}s</button>
    {/each}
    {#if custom}
        <span aria-current="true" class={windowClass(true)} title="Zoomed with the wheel">{windowLabel($plotView.window)}s</span>
    {/if}
{/if}
