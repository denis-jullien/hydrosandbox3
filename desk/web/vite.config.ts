import tailwindcss from '@tailwindcss/vite';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vitest/config';
import { cpSync } from 'fs';

export default defineConfig({
	plugins: [
		tailwindcss(),
		sveltekit(),
		{
			name: 'copy-scripts',
			closeBundle() {
				cpSync('scripts', 'build/scripts', { recursive: true });
			}
		}
	],
	server: {
		watch: {
			ignored: ['**/.venv/**', '**/build/**']
		}
	},
	// Component tests mount Svelte 5 components (happy-dom per file): the browser build under vitest.
	resolve: process.env.VITEST ? { conditions: ['browser'] } : undefined,
	test: {
		include: ['src/**/*.test.ts'],
		environment: 'node'
	}
});
