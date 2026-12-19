<script lang="ts">
    export let label: string;
    export let value: number | undefined;
    export let unit: string;
    /** Text for a card that is not a number (no number format). */
    export let text: string | undefined = undefined;
    export let color: string = "text-slate-900";
</script>

<div class="flex flex-col justify-center items-center h-full px-2 border-r border-slate-100 last:border-0">
    <span class="text-[10px] font-bold uppercase tracking-wider text-slate-600 mb-0.5">{label}</span>
    <div class="flex items-baseline gap-1">
        <span class="text-xl font-bold {color} tabular-nums leading-none">
            {text !== undefined ? text : value !== undefined ? value.toFixed(2) : "-"}
        </span>
        <span class="text-[10px] text-slate-500 font-medium">{unit}</span>
    </div>
</div>