<!--
  / — the workspace: the toolbar, then the dock (the 3D viewer, the stats, the time window and a panel
  per plot, arranged freely and remembered per browser). ?layout=3d|plots|both applies that preset
  once (/viewer redirects to ?layout=3d). The topics that a plot or a stat card uses stream while it is open. Configure Graphs and the
  graphics settings open as side drawers over it.
-->
<script lang="ts">
    import { onMount, untrack } from 'svelte';
    import { page } from '$app/state';
    import { afterNavigate, replaceState } from '$app/navigation';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { bridgeSocketUrl } from '$lib/ros/url';
    import { createPortals } from '$lib/workspace/portals';
    import { knownPanes, presetFromQuery, withoutLayout } from '$lib/workspace/layout';
    import { workspace } from '$lib/workspace/store';
    import { plotView } from '$lib/workspace/plotView';
    import { plotTitle } from '$lib/workspace/plotGroup';
    import WorkspaceToolbar from '$lib/workspace/WorkspaceToolbar.svelte';
    import WorkspaceDock from '$lib/workspace/WorkspaceDock.svelte';
    import WorkspacePanels from '$lib/workspace/WorkspacePanels.svelte';
    import WorkspaceDrawers from '$lib/workspace/WorkspaceDrawers.svelte';

    const portals = createPortals();
    const panes = $derived(knownPanes($graphConfig.plots.map((p, i) => ({ id: p.id, title: plotTitle(p, i) }))));

    // The layout before the dock mounts: the saved one (reconciled), else Both; ?layout= once.
    untrack(() => {
        workspace.load(panes);
        const asked = presetFromQuery(page.url.searchParams);
        if (asked) workspace.preset(asked, panes);
    });

    // ?layout= applied: dropped from the URL (a reload keeps the user's layout), the other parameters
    // kept — once the router is up (replaceState in onMount throws before it is).
    afterNavigate(() => {
        if (!page.url.searchParams.has('layout')) return;
        const url = new URL(page.url);
        url.search = withoutLayout(url.search).slice(1);
        // The current URL (base path included) less one parameter: nothing for resolve() to add.
        // eslint-disable-next-line svelte/no-navigation-without-resolve
        replaceState(url, page.state);
    });

    onMount(() => {
        telemetry.connect(bridgeSocketUrl(window.location.href));
        return telemetry.stream();
    });
    // Live: the plots' range ends at the newest sample.
    $effect(() => plotView.follow(($telemetry.data.get('time') ?? []) as number[]));
</script>

<!-- A layout change still settling is written before the page goes away. -->
<svelte:window onpagehide={workspace.flush} />

<div class="flex h-full w-full flex-col overflow-hidden bg-slate-50">
    <WorkspaceToolbar {panes} />
    <div class="min-h-0 flex-1 p-1">
        <WorkspaceDock {portals} {panes} />
    </div>
    <WorkspacePanels {portals} />
    <WorkspaceDrawers />
</div>
