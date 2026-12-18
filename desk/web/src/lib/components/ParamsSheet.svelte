<script lang="ts">
    import { onMount } from 'svelte';
    import { paramsFiles, type ParamFileMetadata } from '$lib/stores/params-files';
    import { Button } from '$lib/components/ui/button';
    import * as Sheet from '$lib/components/ui/sheet';
    import {
        Save, Upload, Trash2, Star, FileText, Tag, Loader2, AlertCircle, FolderOpen
    } from '@lucide/svelte';
    import SaveParamsDialog from './SaveParamsDialog.svelte';
    import LoadParamsDialog from './LoadParamsDialog.svelte';

    let open = $state(false);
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
            setTimeout(() => {
                if (confirmDelete === filename) confirmDelete = null;
            }, 3000);
        }
    }

    async function handleSetDefault(filename: string) {
        await paramsFiles.setDefault(filename);
    }
</script>

<Sheet.Root bind:open>
    <Sheet.Trigger>
        {#snippet child({ props })}
            <Button {...props} variant="outline" size="sm" class="h-7 text-xs gap-1.5">
                <FolderOpen class="w-3 h-3" />
                Params
            </Button>
        {/snippet}
    </Sheet.Trigger>
    <Sheet.Content side="right" class="w-[400px] sm:w-[480px] overflow-y-auto">
        <Sheet.Header>
            <Sheet.Title class="flex items-center gap-2">
                <FileText class="w-5 h-5" />
                Parameter Files
            </Sheet.Title>
            <Sheet.Description>
                Save and load parameter configurations
            </Sheet.Description>
        </Sheet.Header>

        <div class="py-4 space-y-4">
            <!-- Actions -->
            <div class="flex gap-2">
                <Button
                    variant="default"
                    size="sm"
                    class="flex-1 h-9"
                    onclick={() => showSaveDialog = true}
                    disabled={$paramsFiles.saving}
                >
                    {#if $paramsFiles.saving}
                        <Loader2 class="w-4 h-4 mr-2 animate-spin" />
                    {:else}
                        <Save class="w-4 h-4 mr-2" />
                    {/if}
                    Save Current Parameters
                </Button>
                <Button
                    variant="outline"
                    size="sm"
                    class="h-9 px-3"
                    onclick={() => paramsFiles.refresh()}
                    disabled={$paramsFiles.loading}
                >
                    {#if $paramsFiles.loading}
                        <Loader2 class="w-4 h-4 animate-spin" />
                    {:else}
                        Refresh
                    {/if}
                </Button>
            </div>

            <!-- Error display -->
            {#if $paramsFiles.error}
                <div class="flex items-center gap-2 text-sm text-red-600 bg-red-50 p-3 rounded-lg border border-red-200">
                    <AlertCircle class="w-4 h-4 flex-shrink-0" />
                    <span class="flex-1">{$paramsFiles.error}</span>
                    <button
                        class="text-red-400 hover:text-red-600"
                        onclick={() => paramsFiles.clearError()}
                    >
                        &times;
                    </button>
                </div>
            {/if}

            <!-- File list -->
            <div class="space-y-2">
                <div class="text-xs text-slate-500 font-medium uppercase tracking-wider">
                    Saved Files ({$paramsFiles.files.length})
                </div>

                {#if $paramsFiles.files.length === 0}
                    <div class="text-sm text-slate-400 text-center py-8 bg-slate-50 rounded-lg border border-dashed border-slate-200">
                        No saved parameter files
                    </div>
                {:else}
                    <div class="space-y-2 max-h-[400px] overflow-y-auto pr-1">
                        {#each $paramsFiles.files as file (file.filename)}
                            <div
                                class="group relative p-3 rounded-lg border transition-colors
                                    {file.isDefault
                                        ? 'border-amber-300 bg-amber-50'
                                        : 'border-slate-200 bg-white hover:border-slate-300'}"
                            >
                                <div class="flex items-start justify-between gap-3">
                                    <div class="min-w-0 flex-1">
                                        <div class="flex items-center gap-2">
                                            {#if file.isDefault}
                                                <Star class="w-4 h-4 text-amber-500 fill-amber-500 flex-shrink-0" />
                                            {/if}
                                            <span class="text-sm font-medium text-slate-700 truncate">
                                                {file.filename.replace('.yaml', '')}
                                            </span>
                                        </div>
                                        <div class="text-xs text-slate-400 mt-1">
                                            {formatDate(file.created)}
                                        </div>
                                        {#if file.description}
                                            <div class="text-xs text-slate-500 mt-2 line-clamp-2">
                                                {file.description}
                                            </div>
                                        {/if}
                                        {#if file.tags.length > 0}
                                            <div class="flex flex-wrap gap-1 mt-2">
                                                {#each file.tags as tag}
                                                    <span class="inline-flex items-center gap-1 px-2 py-0.5 text-xs bg-slate-100 text-slate-600 rounded-full">
                                                        <Tag class="w-2.5 h-2.5" />
                                                        {tag}
                                                    </span>
                                                {/each}
                                            </div>
                                        {/if}
                                    </div>

                                    <!-- Actions -->
                                    <div class="flex items-center gap-1">
                                        <Button
                                            variant="outline"
                                            size="sm"
                                            class="h-8 px-3 text-xs"
                                            onclick={() => handleLoad(file)}
                                            disabled={$paramsFiles.applying}
                                        >
                                            <Upload class="w-3 h-3 mr-1" />
                                            Load
                                        </Button>
                                        {#if !file.isDefault}
                                            <Button
                                                variant="ghost"
                                                size="sm"
                                                class="h-8 w-8 p-0"
                                                title="Set as default"
                                                onclick={() => handleSetDefault(file.filename)}
                                            >
                                                <Star class="w-4 h-4" />
                                            </Button>
                                        {/if}
                                        <Button
                                            variant="ghost"
                                            size="sm"
                                            class="h-8 w-8 p-0 {confirmDelete === file.filename ? 'text-red-600 bg-red-50' : ''}"
                                            title={confirmDelete === file.filename ? 'Click again to confirm' : 'Delete'}
                                            onclick={() => handleDelete(file.filename)}
                                        >
                                            <Trash2 class="w-4 h-4" />
                                        </Button>
                                    </div>
                                </div>
                            </div>
                        {/each}
                    </div>
                {/if}
            </div>
        </div>

        <Sheet.Footer>
            <Sheet.Close>
                {#snippet child({ props })}
                    <Button {...props} variant="outline">Close</Button>
                {/snippet}
            </Sheet.Close>
        </Sheet.Footer>
    </Sheet.Content>
</Sheet.Root>

<!-- Dialogs -->
<SaveParamsDialog bind:open={showSaveDialog} />
<LoadParamsDialog bind:open={showLoadDialog} file={selectedFile} />
