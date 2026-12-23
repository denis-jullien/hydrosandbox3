<!--
  SeaCard — top-left HUD next to FlightCard: the sea of the plant
  (/fcs/plant/sea): height, period and direction toward, computed from its components.
-->
<script lang="ts">
    import { Card, CardContent } from '$lib/components/ui/card';
    import { sea } from '$lib/waves/store';

    const calm = $derived($sea.kind === 'calm');
    const summary = $derived.by(() => {
        // Hs: the significant height; Te: the energy period (sea.ts).
        const i = $sea.kind === 'irregular';
        return `${$sea.kind} H${i ? 's' : ''} ${$sea.heightM.toFixed(2)} m · T${i ? 'e' : ''} ${$sea.periodS.toFixed(1)} s · toward ${$sea.directionDeg.toFixed(0)}°`;
    });
</script>

<Card class="py-0 gap-0 bg-slate-900/80 backdrop-blur-sm text-slate-100 border-slate-700 font-mono">
    <CardContent class="p-3 text-xs min-w-[220px]">
        <div class="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">Sea</div>
        <div class="text-slate-50 tabular-nums">{calm ? 'Calm' : summary}</div>
    </CardContent>
</Card>
