<script lang="ts">
    import { onMount } from 'svelte';
    import { paramsFiles, type ParamFileMetadata } from '$lib/stores/params-files';
    import { Button } from '$lib/components/ui/button';
    import { Card, CardContent, CardHeader, CardTitle } from '$lib/components/ui/card';
    import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '$lib/components/ui/collapsible';
    import {
        Save, Upload, Trash2, Star, ChevronDown,
        FileText, Tag, Loader2, AlertCircle
    } from '@lucide/svelte';
    import SaveParamsDialog from './SaveParamsDialog.svelte';
    import LoadParamsDialog from './LoadParamsDialog.svelte';

    let isOpen = $state(true);
    let showSaveDialog = $state(false);
    let showLoadDialog = $state(false);
    let selectedFile = $state<ParamFileMetadata | null>(null);
    let confirmDelete = $state<string | null>(null);

    onMount(() => {
        paramsFiles.refresh();
    });

    function formatDate(isoString: string): string {
        const date = new Date(isoString);
        return date.toLocaleDateString('en-US', {
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
    }

    function handleLoad(file: ParamFileMetadata) {
        selectedFile = file;
        showLoadDialog = true;
    }

    async function handleDelete(filename: string) {
        if (confirmDelete === filename) {
            await paramsFiles.delete(filename);
            confirmDelete = null;
        } else {
            confirmDelete = filename;
            // Auto-clear after 3 seconds
            setTimeout(() => {
                if (confirmDelete === filename) confirmDelete = null;
            }, 3000);
        }
    }

    async function handleSetDefault(filename: string) {
        await paramsFiles.setDefault(filename);
    }
</script>

<Collapsible bind:open={isOpen} class="w-full">
    <Card class="border-slate-200 bg-slate-50/50">
        <CardHeader class="p-3">
            <CollapsibleTrigger class="flex items-center justify-between w-full group">
                <CardTitle class="text-sm font-semibold text-slate-700 flex items-center gap-2">
                    <FileText class="w-4 h-4" />
                    Parameter Files
                </CardTitle>
                <ChevronDown class="w-4 h-4 text-slate-400 transition-transform group-data-[state=open]:rotate-180" />
            </CollapsibleTrigger>
        </CardHeader>

        <CollapsibleContent>
            <CardContent class="p-3 pt-0 space-y-2">
                <!-- Actions -->
                <div class="flex gap-2">
                    <Button
                        variant="outline"
                        size="sm"
                        class="flex-1 text-xs h-8"
                        onclick={() => showSaveDialog = true}
                        disabled={$paramsFiles.saving}
                    >
                        {#if $paramsFiles.saving}
                            <Loader2 class="w-3 h-3 mr-1 animate-spin" />
                        {:else}
                            <Save class="w-3 h-3 mr-1" />
                        {/if}
                        Save Current
                    </Button>
                    <Button
                        variant="ghost"
                        size="sm"
                        class="text-xs h-8 px-2"
                        onclick={() => paramsFiles.refresh()}
                        disabled={$paramsFiles.loading}
                    >
                        {#if $paramsFiles.loading}
                            <Loader2 class="w-3 h-3 animate-spin" />
                        {:else}
                            Refresh
                        {/if}
                    </Button>
                </div>

                <!-- Error display -->
                {#if $paramsFiles.error}
                    <div class="flex items-center gap-2 text-xs text-red-600 bg-red-50 p-2 rounded">
                        <AlertCircle class="w-3 h-3" />
                        {$paramsFiles.error}
                        <button
                            class="ml-auto text-red-400 hover:text-red-600"
                            onclick={() => paramsFiles.clearError()}
                        >
                            ×
                        </button>
                    </div>
                {/if}

                <!-- File list -->
                <div class="space-y-1 max-h-[300px] overflow-y-auto">
                    {#if $paramsFiles.files.length === 0}
                        <div class="text-xs text-slate-400 text-center py-4">
                            No saved parameter files
                        </div>
                    {:else}
                        {#each $paramsFiles.files as file (file.filename)}
                            <div
                                class="group relative p-2 rounded border transition-colors
                                    {file.isDefault
                                        ? 'border-amber-300 bg-amber-50'
                                        : 'border-slate-200 bg-white hover:border-slate-300'}"
                            >
                                <!-- File info -->
                                <div class="flex items-start justify-between gap-2">
                                    <div class="min-w-0 flex-1">
                                        <div class="flex items-center gap-1">
                                            {#if file.isDefault}
                                                <Star class="w-3 h-3 text-amber-500 fill-amber-500 flex-shrink-0" />
                                            {/if}
                                            <span class="text-xs font-medium text-slate-700 truncate">
                                                {file.filename.replace('.yaml', '')}
                                            </span>
                                        </div>
                                        <div class="text-[10px] text-slate-400 mt-0.5">
                                            {formatDate(file.created)}
                                        </div>
                                        {#if file.description}
                                            <div class="text-[10px] text-slate-500 mt-1 line-clamp-2">
                                                {file.description}
                                            </div>
                                        {/if}
                                        {#if file.tags.length > 0}
                                            <div class="flex flex-wrap gap-1 mt-1">
                                                {#each file.tags as tag}
                                                    <span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] bg-slate-100 text-slate-600 rounded">
                                                        <Tag class="w-2 h-2" />
                                                        {tag}
                                                    </span>
                                                {/each}
                                            </div>
                                        {/if}
                                    </div>

                                    <!-- Actions -->
                                    <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                                        <Button
                                            variant="ghost"
                                            size="sm"
                                            class="h-6 w-6 p-0"
                                            title="Load parameters"
                                            onclick={() => handleLoad(file)}
                                            disabled={$paramsFiles.applying}
                                        >
                                            <Upload class="w-3 h-3" />
                                        </Button>
                                        {#if !file.isDefault}
                                            <Button
                                                variant="ghost"
                                                size="sm"
                                                class="h-6 w-6 p-0"
                                                title="Set as default"
                                                onclick={() => handleSetDefault(file.filename)}
                                            >
                                                <Star class="w-3 h-3" />
                                            </Button>
                                        {/if}
                                        <Button
                                            variant="ghost"
                                            size="sm"
                                            class="h-6 w-6 p-0 {confirmDelete === file.filename ? 'text-red-600 bg-red-50' : ''}"
                                            title={confirmDelete === file.filename ? 'Click again to confirm' : 'Delete'}
                                            onclick={() => handleDelete(file.filename)}
                                        >
                                            <Trash2 class="w-3 h-3" />
                                        </Button>
                                    </div>
                                </div>
                            </div>
                        {/each}
                    {/if}
                </div>
            </CardContent>
        </CollapsibleContent>
    </Card>
</Collapsible>

<!-- Dialogs -->
<SaveParamsDialog bind:open={showSaveDialog} />
<LoadParamsDialog bind:open={showLoadDialog} file={selectedFile} />
