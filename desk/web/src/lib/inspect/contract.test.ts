import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// pycontrol's checkout: where FCS_PYCONTROL says, else where it sits beside this repository
const pycontrol = process.env.FCS_PYCONTROL ?? '../fcs-poc-python-workspace/fcs-poc-pycontrol';

describe('the contract with pycontrol', () => {
	// skipped, and said so, where there is no checkout to compare with
	it.skipIf(!existsSync(join(pycontrol, 'tests', 'data')))(
		"is kept: the document-*.json fixtures are pycontrol's golden documents, byte for byte",
		() => {
			const { status, stderr } = spawnSync(
				process.execPath,
				['scripts/sync-contract.mjs', pycontrol, '--check'],
				{ encoding: 'utf8' }
			);
			expect(stderr).toBe(''); // each fixture that differs, by name
			expect(status).toBe(0);
		}
	);
});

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
