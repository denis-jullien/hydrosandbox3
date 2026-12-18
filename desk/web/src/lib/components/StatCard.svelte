<script lang="ts">
    import { Card, CardContent } from "$lib/components/ui/card";
    
    export let label: string;
    export let value: number | undefined;
    export let unit: string;
    export let color: string = "text-slate-900"; // Default text color

    // Format number: if undefined, show dash. Else show 2 decimals.
    $: displayValue = value !== undefined ? value.toFixed(2) : "-";
</script>

<Card class="bg-white shadow-sm border-slate-200">
    <CardContent class="p-4 flex flex-col items-start">
        <span class="text-[10px] font-bold uppercase tracking-wider text-slate-500">{label}</span>
        <div class="flex items-baseline gap-1">
            <span class="text-2xl font-bold {color} tabular-nums">
                {displayValue}
            </span>
            <span class="text-xs text-slate-400 font-medium">{unit}</span>
        </div>
    </CardContent>
</Card>