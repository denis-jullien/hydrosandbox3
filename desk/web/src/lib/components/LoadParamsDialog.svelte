<script lang="ts">
    import { paramsFiles, type ParamFileMetadata } from '$lib/stores/params-files';
    import { Button } from '$lib/components/ui/button';
    import {
        Sheet, SheetContent, SheetHeader, SheetTitle,
        SheetDescription, SheetFooter, SheetClose
    } from '$lib/components/ui/sheet';
    import { Upload, Loader2, AlertTriangle, Star, Tag } from '@lucide/svelte';

    interface Props {
        open: boolean;
        file: ParamFileMetadata | null;
    }

    let { open = $bindable(false), file }: Props = $props();

    let loading = $state(false);
    let error = $state<string | null>(null);

    function formatDate(isoString: string): string {
        const date = new Date(isoString);
        return date.toLocaleDateString('en-US', {
            weekday: 'short',
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
    }

    async function handleLoad() {
        if (!file) return;

        loading = true;
        error = null;

        try {
            await paramsFiles.load(file.filename);
            open = false;
        } catch (e) {
            error = e instanceof Error ? e.message : 'Failed to load parameters';
        } finally {
            loading = false;
        }
    }

    $effect(() => {
        if (!open) {
            error = null;
        }
    });
</script>

<Sheet bind:open>
    <SheetContent side="right" class="w-[340px] sm:w-[400px] bg-white">
        <SheetHeader>
            <SheetTitle class="text-slate-900">Load Parameters</SheetTitle>
            <SheetDescription class="text-slate-500">
                Apply saved parameters to the ROS2 node.
            </SheetDescription>
        </SheetHeader>

        {#if file}
            <div class="py-4 space-y-4">
                <!-- File info card -->
                <div class="p-4 rounded-lg border border-slate-200 bg-slate-50 space-y-3">
                    <div class="flex items-start gap-2">
                        {#if file.isDefault}
                            <Star class="w-4 h-4 text-amber-500 fill-amber-500 mt-0.5" />
                        {/if}
                        <div class="flex-1 min-w-0">
                            <div class="font-medium text-slate-900 break-all">
                                {file.filename}
                            </div>
                            <div class="text-sm text-slate-500 mt-1">
                                {formatDate(file.created)}
                            </div>
                        </div>
                    </div>

                    {#if file.description}
                        <div class="text-sm text-slate-600 pt-2 border-t border-slate-200">
                            {file.description}
                        </div>
                    {/if}

                    {#if file.tags.length > 0}
                        <div class="flex flex-wrap gap-1 pt-2 border-t border-slate-200">
                            {#each file.tags as tag}
                                <span class="inline-flex items-center gap-1 px-2 py-0.5 text-xs bg-slate-200 text-slate-600 rounded">
                                    <Tag class="w-2.5 h-2.5" />
                                    {tag}
                                </span>
                            {/each}
                        </div>
                    {/if}
                </div>

                <!-- Warning -->
                <div class="flex gap-3 p-3 rounded-lg bg-amber-50 border border-amber-200">
                    <AlertTriangle class="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
                    <div class="text-sm text-amber-800">
                        <div class="font-medium">This will overwrite current parameters</div>
                        <div class="mt-1 text-amber-700">
                            All current parameter values will be replaced with the values from this file.
                            Consider saving current parameters first.
                        </div>
                    </div>
                </div>

                <!-- Error -->
                {#if error}
                    <div class="p-2 text-sm text-red-600 bg-red-50 rounded border border-red-200">
                        {error}
                    </div>
                {/if}
            </div>
        {/if}

        <SheetFooter class="gap-2">
            <SheetClose>
                <Button variant="outline">
                    Cancel
                </Button>
            </SheetClose>
            <Button
                onclick={handleLoad}
                disabled={loading || !file}
                class="bg-blue-600 hover:bg-blue-700"
            >
                {#if loading}
                    <Loader2 class="w-4 h-4 mr-2 animate-spin" />
                    Loading...
                {:else}
                    <Upload class="w-4 h-4 mr-2" />
                    Load Parameters
                {/if}
            </Button>
        </SheetFooter>
    </SheetContent>
</Sheet>
