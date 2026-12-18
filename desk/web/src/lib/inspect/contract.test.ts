import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe("the view's colours", () => {
	const DIRECTORY = 'src/lib/inspect';
	const sources = readdirSync(DIRECTORY).filter(
		(name) => /\.(svelte|ts)$/.test(name) && !name.endsWith('.test.ts')
	);

	it("are the theme's, by name: no colour is written out in src/lib/inspect", () => {
		expect(sources.length).toBeGreaterThan(15);
		for (const name of sources) {
			const written = readFileSync(join(DIRECTORY, name), 'utf8').match(
				/#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?|oklch)\(/g
			);
			expect(written, name).toBeNull();
		}
	});
});
