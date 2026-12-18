<script lang="ts">
    import { paramsFiles } from '$lib/stores/params-files';
    import { Button } from '$lib/components/ui/button';
    import { Input } from '$lib/components/ui/input';
    import { Label } from '$lib/components/ui/label';
    import {
        Sheet, SheetContent, SheetHeader, SheetTitle,
        SheetDescription, SheetFooter, SheetClose
    } from '$lib/components/ui/sheet';
    import { Save, Loader2, X, Plus } from '@lucide/svelte';

    interface Props {
        open: boolean;
    }

    let { open = $bindable(false) }: Props = $props();

    let name = $state('');
    let description = $state('');
    let tagInput = $state('');
    let tags = $state<string[]>([]);
    let saving = $state(false);
    let error = $state<string | null>(null);

    function reset() {
        name = '';
        description = '';
        tagInput = '';
        tags = [];
        error = null;
    }

    function addTag() {
        const tag = tagInput.trim().toLowerCase();
        if (tag && !tags.includes(tag)) {
            tags = [...tags, tag];
        }
        tagInput = '';
    }

    function removeTag(tag: string) {
        tags = tags.filter(t => t !== tag);
    }

    function handleTagKeydown(e: KeyboardEvent) {
        if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault();
            addTag();
        }
    }

    async function handleSave() {
        saving = true;
        error = null;

        try {
            await paramsFiles.save({
                name: name.trim() || undefined,
                description: description.trim() || undefined,
                tags: tags.length > 0 ? tags : undefined
            });
            reset();
            open = false;
        } catch (e) {
            error = e instanceof Error ? e.message : 'Failed to save';
        } finally {
            saving = false;
        }
    }

    $effect(() => {
        if (!open) {
            reset();
        }
    });
</script>

<Sheet bind:open>
    <SheetContent side="right" class="w-[340px] sm:w-[400px] bg-white">
        <SheetHeader>
            <SheetTitle class="text-slate-900">Save Parameters</SheetTitle>
            <SheetDescription class="text-slate-500">
                Save current parameter values to a file for later use.
            </SheetDescription>
        </SheetHeader>

        <div class="py-4 space-y-4">
            <!-- Name -->
            <div class="space-y-2">
                <Label for="name" class="text-slate-700">Name (optional)</Label>
                <Input
                    id="name"
                    bind:value={name}
                    placeholder="e.g., tuned_settings"
                    class="bg-white border-slate-200"
                />
                <p class="text-xs text-slate-400">
                    Leave empty for timestamp-only filename
                </p>
            </div>

            <!-- Description -->
            <div class="space-y-2">
                <Label for="description" class="text-slate-700">Description (optional)</Label>
                <Input
                    id="description"
                    bind:value={description}
                    placeholder="e.g., Settings after sea trial #3"
                    class="bg-white border-slate-200"
                />
            </div>

            <!-- Tags -->
            <div class="space-y-2">
                <Label class="text-slate-700">Tags (optional)</Label>
                <div class="flex gap-2">
                    <Input
                        bind:value={tagInput}
                        placeholder="Add tag..."
                        class="flex-1 bg-white border-slate-200"
                        onkeydown={handleTagKeydown}
                    />
                    <Button
                        variant="outline"
                        size="sm"
                        class="px-2"
                        onclick={addTag}
                        disabled={!tagInput.trim()}
                    >
                        <Plus class="w-4 h-4" />
                    </Button>
                </div>
                {#if tags.length > 0}
                    <div class="flex flex-wrap gap-1 mt-2">
                        {#each tags as tag}
                            <span class="inline-flex items-center gap-1 px-2 py-1 text-xs bg-blue-100 text-blue-700 rounded">
                                {tag}
                                <button
                                    type="button"
                                    class="hover:text-blue-900"
                                    onclick={() => removeTag(tag)}
                                >
                                    <X class="w-3 h-3" />
                                </button>
                            </span>
                        {/each}
                    </div>
                {/if}
            </div>

            <!-- Error -->
            {#if error}
                <div class="p-2 text-sm text-red-600 bg-red-50 rounded border border-red-200">
                    {error}
                </div>
            {/if}
        </div>

        <SheetFooter class="gap-2">
            <SheetClose>
                <Button variant="outline">
                    Cancel
                </Button>
            </SheetClose>
            <Button onclick={handleSave} disabled={saving}>
                {#if saving}
                    <Loader2 class="w-4 h-4 mr-2 animate-spin" />
                    Saving...
                {:else}
                    <Save class="w-4 h-4 mr-2" />
                    Save
                {/if}
            </Button>
        </SheetFooter>
    </SheetContent>
</Sheet>
