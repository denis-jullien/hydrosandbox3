// The controller document's contract, copied from pycontrol: its golden documents are what
// src/lib/inspect is built and tested against.
//
//   node scripts/sync-contract.mjs <path to fcs-poc-pycontrol>           copy them here
//   node scripts/sync-contract.mjs <path to fcs-poc-pycontrol> --check   fail if they differ
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [source, flag] = process.argv.slice(2);
if (!source) {
	console.error('usage: node scripts/sync-contract.mjs <path to fcs-poc-pycontrol> [--check]');
	process.exit(2);
}
const from = join(source, 'tests', 'data');
const to = join('src', 'lib', 'inspect', 'fixtures');
const names = readdirSync(from).filter((name) => /^document-.*\.json$/.test(name));
if (!names.length) {
	console.error(`no document-*.json in ${from}`);
	process.exit(2);
}
let stale = 0;
for (const name of names) {
	const golden = readFileSync(join(from, name));
	if (flag === '--check') {
		let here = null;
		try {
			here = readFileSync(join(to, name));
		} catch {
			/* missing counts as stale */
		}
		if (!here || !golden.equals(here)) {
			console.error(`${name}: differs from pycontrol's`);
			stale++;
		}
	} else {
		writeFileSync(join(to, name), golden);
		console.log(`${name}: copied`);
	}
}
process.exit(stale ? 1 : 0);
