<script lang="ts">
	import './layout.css';
	import { SidebarProvider, SidebarTrigger } from "$lib/components/ui/sidebar";
	import AppSidebar from "$lib/components/AppSidebar.svelte";
</script>

<SidebarProvider>
	<AppSidebar />
	<!-- Changed: bg-slate-50, text-slate-900 -->
	<main class="flex-1 overflow-hidden flex flex-col h-screen w-full bg-slate-50 text-slate-900">

		<slot />
	</main>
</SidebarProvider>