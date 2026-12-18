<!--
  ParamControl — one parameter, whatever its source (params/source TrackedRow). − / + are the
  control (pointer events only — one tap is one step on a touchscreen too; a hold repeats and
  accelerates with the step it started with: params/press), sized from the parameter's step, its
  range, else its value; a typed value applies on enter / blur; the bar only shows the value in a
  declared range. A string with fixed values (row.options) is a choice among them (a value the node
  holds outside the list shown, marked). After the label, its write's state: … sending, ✓ confirmed, ! the node holds
  another value, ? no reply (tap it to send again).
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import type { TrackedRow } from '$lib/params/source';
    import type { ParamValue } from '$lib/params/row';
    import { applyTyped, hasRange, nudge, parseTyped, stepFor } from '$lib/components/paramControl';
    import { createPress } from '$lib/params/press';
    import { Switch } from '$lib/components/ui/switch';
    import { Input } from '$lib/components/ui/input';
    import { Label } from '$lib/components/ui/label';
    import { Button } from '$lib/components/ui/button';
    import * as Select from '$lib/components/ui/select';

    let { row, onSet }: { row: TrackedRow; onSet: (v: ParamValue) => void } = $props();

    const isInt = $derived(row.kind === 'int');
    const num = $derived(typeof row.shown === 'number' ? row.shown : Number(row.shown) || 0);
    const ranged = $derived(hasRange(row.min, row.max));
    const fmt = (v: ParamValue | undefined): string => (typeof v === 'number' ? String(parseFloat(v.toPrecision(6))) : String(v ?? ''));

    // A hold steps from its own last write (not a value the node has yet to report), by the step it
    // started with (9.9 → 10 → 10.1, not 11).
    let current = 0;
    let step = 0;
    $effect(() => {
        current = num;
    });
    const press = createPress((direction, multiplier) => {
        const next = nudge(current, direction, { min: row.min, max: row.max, step: step * multiplier, integer: isInt });
        if (next === current) return false;           // the end of the range: the press ends
        current = next;
        onSet(next);
        return true;
    });
    onDestroy(press.up);

    // A typed value (a decimal comma too); the field then shows what was sent — or, for no number,
    // the value shown again (never text that was not written).
    function typed(e: Event): void {
        const input = e.currentTarget as HTMLInputElement;
        const n = parseTyped(input.value, isInt);
        if (n === null) {
            input.value = fmt(row.shown);
            return;
        }
        const v = applyTyped(n, { min: row.min, max: row.max, step: row.step, integer: isInt });
        input.value = fmt(v);
        onSet(v);
    }

    /** − / + pressed: the primary button only (a right-click's context menu would swallow its release),
     *  the pointer captured so the release always reaches the button (its capture lost: the press ends). */
    function pressDown(e: PointerEvent, direction: 1 | -1): void {
        if (e.button !== 0) return;
        e.preventDefault();
        (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
        step = stepFor({ min: row.min, max: row.max, step: row.step, integer: isInt, value: num });
        press.down(direction);
    }

    const STATUS = {
        pending: { mark: '…', tone: 'text-slate-400', title: 'Sending' },
        confirmed: { mark: '✓', tone: 'text-emerald-600', title: 'Confirmed by the node' },
        flagged: { mark: '!', tone: 'text-red-600', title: 'The node holds another value' },
        unconfirmed: { mark: '?', tone: 'text-amber-600', title: 'No reply from the node' },
    } as const;
    const labelClass = 'block min-w-0 flex-1 truncate text-xs font-medium text-slate-400';
    const buttonClass = 'h-9 w-10 shrink-0 select-none text-lg touch-none';
</script>

<!-- A hold ends when the window loses focus (a release elsewhere never reaches the button). -->
<svelte:window onblur={press.up} />

<!-- The write's state, on the label's line (no extra height). -->
{#snippet status()}
    {#if row.write.status === 'unconfirmed' && row.write.written !== undefined}
        {@const again = row.write.written}
        <button type="button" class="-my-1 shrink-0 px-2 py-1 text-xs font-bold leading-none text-amber-600"
            onclick={() => onSet(again)} aria-label="Send {fmt(again)} again" title="No reply from the node — tap to send {fmt(again)} again">?</button>
    {:else if row.write.status !== 'idle'}
        {@const s = STATUS[row.write.status]}
        <span class="shrink-0 text-xs font-bold leading-none {s.tone}"
            title={row.write.status === 'flagged' ? `The node holds ${fmt(row.shown)}` : s.title}>{s.mark}</span>
    {/if}
{/snippet}

<div class="mb-2 space-y-1 {row.readOnly ? 'pointer-events-none opacity-50' : ''}">
    {#if row.kind === 'bool'}
        <div class="flex items-center justify-between gap-2">
            <Label class={labelClass} title={row.description || row.name}>{row.label}</Label>
            {@render status()}
            <Switch checked={row.shown === true} disabled={row.readOnly} onCheckedChange={(v) => onSet(v)} />
        </div>
    {:else}
        <div class="flex items-center gap-1">
            <Label class={labelClass} title={row.description || row.name}>
                {row.label}{#if row.unit}<span class="text-slate-500"> [{row.unit}]</span>{/if}
            </Label>
            {@render status()}
        </div>
        {#if row.kind === 'string' && row.options}
            {@const shown = String(row.shown)}
            {@const unlisted = !row.options.includes(shown)}
            <Select.Root type="single" value={shown} disabled={row.readOnly} onValueChange={(v) => { if (v !== shown) onSet(v); }}>
                <Select.Trigger class="h-9 w-full font-mono text-sm" aria-label={row.label}
                    title={unlisted ? `${shown} is not one of ${row.options.join(', ')}` : undefined}>
                    <span class="truncate">{shown}{#if unlisted}<span class="text-amber-600"> (not listed)</span>{/if}</span>
                </Select.Trigger>
                <Select.Content>
                    {#if unlisted}
                        <Select.Item value={shown} label={shown} disabled class="font-mono">{shown} (not listed)</Select.Item>
                    {/if}
                    {#each row.options as option (option)}
                        <Select.Item value={option} label={option} class="font-mono">{option}</Select.Item>
                    {/each}
                </Select.Content>
            </Select.Root>
        {:else if row.kind === 'string'}
            <Input class="h-9 font-mono text-sm" value={String(row.shown)} disabled={row.readOnly}
                onchange={(e) => onSet((e.currentTarget as HTMLInputElement).value)} />
        {:else}
            <div class="flex items-center gap-1">
                <Button variant="outline" size="icon-sm" class={buttonClass} disabled={row.readOnly || (row.min !== undefined && num <= row.min)}
                    onpointerdown={(e: PointerEvent) => pressDown(e, -1)} onpointerup={press.up} onpointerleave={press.up} onpointercancel={press.up}
                    onlostpointercapture={press.up} oncontextmenu={(e: Event) => e.preventDefault()}
                    aria-label="Decrease {row.label}">−</Button>
                <Input type="text" inputmode={isInt ? 'numeric' : 'decimal'} value={fmt(row.shown)} disabled={row.readOnly}
                    class="h-9 min-w-0 flex-1 text-center font-mono text-sm touch-manipulation"
                    onchange={typed} onkeydown={(e: KeyboardEvent) => { if (e.key === 'Enter') (e.currentTarget as HTMLInputElement).blur(); }} />
                <Button variant="outline" size="icon-sm" class={buttonClass} disabled={row.readOnly || (row.max !== undefined && num >= row.max)}
                    onpointerdown={(e: PointerEvent) => pressDown(e, 1)} onpointerup={press.up} onpointerleave={press.up} onpointercancel={press.up}
                    onlostpointercapture={press.up} oncontextmenu={(e: Event) => e.preventDefault()}
                    aria-label="Increase {row.label}">+</Button>
            </div>
            {#if ranged && row.min !== undefined && row.max !== undefined}
                <div class="relative h-1.5 overflow-hidden rounded-full bg-muted">
                    <div class="absolute inset-y-0 left-0 rounded-full bg-primary transition-[width] duration-75"
                        style="width: {Math.max(0, Math.min(100, ((num - row.min) / (row.max - row.min)) * 100))}%"></div>
                </div>
                <div class="flex justify-between px-0.5 font-mono text-[10px] text-slate-500">
                    <span>{fmt(row.min)}</span><span>{fmt(row.max)}</span>
                </div>
            {/if}
        {/if}
    {/if}
</div>
